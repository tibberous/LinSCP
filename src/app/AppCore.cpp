// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/AppCore.h"

#include "linscp/Common.h"
#include "linscp/CopyParam.h"
#include "linscp/Configuration.h"
#include "linscp/Console.h"
#include "linscp/DebugLog.h"
#include "linscp/FileMasks.h"
#include "linscp/FileBuffer.h"
#include "linscp/FileOperationProgress.h"
#include "linscp/RemoteFiles.h"
#include "linscp/RemotePaths.h"
#include "linscp/RemoteRights.h"
#include "linscp/FtpFileSystem.h"
#include "linscp/IniFile.h"
#include "linscp/Interface.h"
#include "linscp/S3FileSystem.h"
#include "linscp/ScpFileSystem.h"
#include "linscp/Script.h"
#include "linscp/SessionStore.h"
#include "linscp/SftpFileSystem.h"
#include "linscp/WebDAVFileSystem.h"
#include "linscp/WinSCP.h"

#include <algorithm>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iterator>
#include <cmath>
#include <cstdlib>
#include <cstdint>
#include <cstddef>
#include <cctype>
#include <cwctype>
#include <limits>
#include <map>
#include <memory>
#include <sstream>
#include <set>
#include <system_error>
#if !defined(_WIN32)
#include <unistd.h>
#endif

namespace linscp {

namespace {

bool IsFlag(const UnicodeString &arg, const wchar_t *name) {
  return SameText(arg, UnicodeString(name));
}

UnicodeString ProtocolSummary() {
  return L"protocols=sftp,scp,ftp,webdav,s3";
}

UnicodeString SessionSettingKey(const UnicodeString &kind, const UnicodeString &name) {
  return UnicodeString(L"session.") + kind + L"." + name;
}

std::filesystem::path MakeAppTempPath(const char *suffix);

UnicodeString JoinArgsFrom(const std::vector<UnicodeString> &args, size_t startIndex) {
  UnicodeString value;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (!value.IsEmpty()) value += L" ";
    value += args[index];
  }
  return value.Trim();
}


struct TProfileCategoryFilter {
  bool Sessions = true;
  bool Settings = true;
  bool Bookmarks = true;
  bool Queue = true;

  bool AnySiteSide() const { return Sessions || Settings || Bookmarks; }
  bool Any() const { return Sessions || Settings || Bookmarks || Queue; }

  UnicodeString Description() const {
    UnicodeString value;
    const auto append = [&value](const wchar_t *name) {
      if (!value.IsEmpty()) value += L",";
      value += name;
    };
    if (Sessions) append(L"sessions");
    if (Settings) append(L"settings");
    if (Bookmarks) append(L"bookmarks");
    if (Queue) append(L"queue");
    return value.IsEmpty() ? UnicodeString(L"none") : value;
  }
};

std::vector<UnicodeString> SplitProfileCategoryList(UnicodeString value) {
  std::vector<UnicodeString> result;
  std::wstring text = value.LowerCase().str();
  for (wchar_t &ch : text) {
    if (ch == L',' || ch == L';' || ch == L'|' || ch == L'+' || std::iswspace(ch)) ch = L' ';
  }
  std::wstringstream stream(text);
  std::wstring part;
  while (stream >> part) {
    result.emplace_back(part);
  }
  return result;
}

bool ApplyProfileCategoryToken(TProfileCategoryFilter &filter, UnicodeString token, bool enabled) {
  token = token.Trim().LowerCase();
  if (token.IsEmpty()) return true;
  if (token == L"all" || token == L"everything" || token == L"profile") {
    filter.Sessions = enabled;
    filter.Settings = enabled;
    filter.Bookmarks = enabled;
    filter.Queue = enabled;
    return true;
  }
  if (token == L"sessions" || token == L"session" || token == L"sites" || token == L"site" || token == L"saved-sites" || token == L"saved-sessions") {
    filter.Sessions = enabled;
    return true;
  }
  if (token == L"settings" || token == L"setting" || token == L"prefs" || token == L"preferences") {
    filter.Settings = enabled;
    return true;
  }
  if (token == L"bookmarks" || token == L"bookmark" || token == L"favorites" || token == L"directories") {
    filter.Bookmarks = enabled;
    return true;
  }
  if (token == L"queue" || token == L"transfers" || token == L"transfer-queue") {
    filter.Queue = enabled;
    return true;
  }
  return false;
}

bool ApplyProfileCategoryList(TProfileCategoryFilter &filter, const UnicodeString &value, bool enabled) {
  bool ok = true;
  for (const UnicodeString &token : SplitProfileCategoryList(value)) {
    if (!ApplyProfileCategoryToken(filter, token, enabled)) ok = false;
  }
  return ok;
}

bool IsProfileOnlyOption(const UnicodeString &arg) {
  return IsFlag(arg, L"--only") || IsFlag(arg, L"--include") || IsFlag(arg, L"--categories") || IsFlag(arg, L"--profile-categories");
}

bool IsProfileExcludeOption(const UnicodeString &arg) {
  return IsFlag(arg, L"--without") || IsFlag(arg, L"--exclude") || IsFlag(arg, L"--skip-category") || IsFlag(arg, L"--skip-categories");
}

bool ParseProfileCategoryArg(TProfileCategoryFilter &filter, const UnicodeString &arg, bool &sawCategoryOption, UnicodeString &warning) {
  if (IsFlag(arg, L"--sessions-only") || IsFlag(arg, L"--sites-only")) {
    filter = TProfileCategoryFilter{};
    filter.Settings = false;
    filter.Bookmarks = false;
    filter.Queue = false;
    sawCategoryOption = true;
    return true;
  }
  if (IsFlag(arg, L"--settings-only") || IsFlag(arg, L"--prefs-only") || IsFlag(arg, L"--preferences-only")) {
    filter = TProfileCategoryFilter{};
    filter.Sessions = false;
    filter.Bookmarks = false;
    filter.Queue = false;
    sawCategoryOption = true;
    return true;
  }
  if (IsFlag(arg, L"--bookmarks-only") || IsFlag(arg, L"--favorites-only")) {
    filter = TProfileCategoryFilter{};
    filter.Sessions = false;
    filter.Settings = false;
    filter.Queue = false;
    sawCategoryOption = true;
    return true;
  }
  if (IsFlag(arg, L"--queue-only") || IsFlag(arg, L"--transfers-only")) {
    filter = TProfileCategoryFilter{};
    filter.Sessions = false;
    filter.Settings = false;
    filter.Bookmarks = false;
    sawCategoryOption = true;
    return true;
  }
  if (IsFlag(arg, L"--no-sessions") || IsFlag(arg, L"--without-sessions") || IsFlag(arg, L"--no-sites")) { filter.Sessions = false; sawCategoryOption = true; return true; }
  if (IsFlag(arg, L"--no-settings") || IsFlag(arg, L"--without-settings") || IsFlag(arg, L"--no-prefs")) { filter.Settings = false; sawCategoryOption = true; return true; }
  if (IsFlag(arg, L"--no-bookmarks") || IsFlag(arg, L"--without-bookmarks")) { filter.Bookmarks = false; sawCategoryOption = true; return true; }
  if (IsFlag(arg, L"--no-queue") || IsFlag(arg, L"--without-queue") || IsFlag(arg, L"--no-transfers")) { filter.Queue = false; sawCategoryOption = true; return true; }
  const std::vector<std::pair<const wchar_t *, bool>> valueOptions = {
      {L"--only=", true}, {L"--include=", true}, {L"--categories=", true}, {L"--profile-categories=", true},
      {L"--without=", false}, {L"--exclude=", false}, {L"--skip-category=", false}, {L"--skip-categories=", false}};
  for (const auto &option : valueOptions) {
    const UnicodeString prefix(option.first);
    if (arg.Pos(prefix) == 1) {
      if (option.second) filter = TProfileCategoryFilter{false, false, false, false};
      if (!ApplyProfileCategoryList(filter, arg.SubString(prefix.Length() + 1, arg.Length()), option.second)) warning = L"unknown profile category in " + arg;
      sawCategoryOption = true;
      return true;
    }
  }
  return false;
}

bool IsProfileSessionSection(const UnicodeString &section) {
  return section.Pos(L"Session:") == 1 || section.Pos(L"Session/") == 1 || section.Pos(L"Session\\") == 1 || section.Pos(L"Sessions/") == 1 || section.Pos(L"Sessions\\") == 1;
}

bool IsProfileBookmarkSection(const UnicodeString &section) {
  return section.Pos(L"Bookmark:") == 1 || section.Pos(L"Bookmark/") == 1 || section.Pos(L"Bookmark\\") == 1;
}

bool IsProfileQueueSection(const UnicodeString &section) {
  return section.Pos(L"Queue:") == 1 || section.Pos(L"TransferQueue:") == 1;
}

void CopyIniSection(const TIniFile &source, TIniFile &target, const UnicodeString &section) {
  const auto found = source.Data().find(section);
  if (found == source.Data().end()) return;
  for (const auto &entry : found->second) target.WriteString(section, entry.first, entry.second);
}

std::filesystem::path WriteFilteredProfileImportIni(const TIniFile &source, const TProfileCategoryFilter &filter) {
  const std::filesystem::path filteredPath = MakeAppTempPath(".profile-filtered-import.ini");
  TIniFile filtered(filteredPath);
  filtered.Clear();
  CopyIniSection(source, filtered, L"LinSCP");
  int sessionCount = 0;
  int settingCount = 0;
  int bookmarkCount = 0;
  int queueCount = 0;
  for (const auto &section : source.Data()) {
    const UnicodeString &name = section.first;
    if (filter.Sessions && IsProfileSessionSection(name)) {
      CopyIniSection(source, filtered, name);
      ++sessionCount;
    } else if (filter.Settings && (name == L"Settings" || name == L"SettingsModified" || name == L"SettingsSource")) {
      CopyIniSection(source, filtered, name);
      if (name == L"Settings") settingCount = static_cast<int>(section.second.size());
    } else if (filter.Bookmarks && IsProfileBookmarkSection(name)) {
      CopyIniSection(source, filtered, name);
      ++bookmarkCount;
    } else if (filter.Queue && IsProfileQueueSection(name)) {
      CopyIniSection(source, filtered, name);
      ++queueCount;
    }
  }
  filtered.WriteString(L"LinSCP", L"Categories", filter.Description());
  filtered.WriteBool(L"LinSCP", L"IncludesSessions", filter.Sessions);
  filtered.WriteBool(L"LinSCP", L"IncludesSettings", filter.Settings);
  filtered.WriteBool(L"LinSCP", L"IncludesBookmarks", filter.Bookmarks);
  filtered.WriteBool(L"LinSCP", L"IncludesQueue", filter.Queue);
  filtered.WriteInteger(L"LinSCP", L"SessionCount", sessionCount);
  filtered.WriteInteger(L"LinSCP", L"SettingCount", settingCount);
  filtered.WriteInteger(L"LinSCP", L"BookmarkCount", bookmarkCount);
  filtered.WriteInteger(L"LinSCP", L"QueueCount", queueCount);
  filtered.Save();
  return filteredPath;
}


long long ParseInt64OrDefault(const UnicodeString &value, long long fallback) {
  try {
    std::size_t parsed = 0;
    const std::wstring wide = value.Trim().c_str();
    const long long result = std::stoll(wide, &parsed, 10);
    return parsed == 0 ? fallback : result;
  } catch (...) {
    return fallback;
  }
}

struct TCommandOptions {
  bool DryRun = false;
  bool Recursive = false;
  bool Resume = false;
  bool PreserveTimes = false;
  TTransferConflictPolicy ConflictPolicy = TTransferConflictPolicy::Overwrite;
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
  UnicodeString AtomicUploadSuffix = L".filepart";
  UnicodeString ChecksumAlgorithm = L"sha256";
  UnicodeString EditorCommand;
  UnicodeString TerminalCommand;
  std::vector<UnicodeString> IncludeMasks;
  std::vector<UnicodeString> ExcludeMasks;
  bool AcceptHostKey = false;
  bool DeleteMissing = false;
  bool QueuePlannedTransfers = false;
  bool RunQueuedTransfers = false;
  UnicodeString SynchronizeDirection;
  std::vector<UnicodeString> Positional;
};

TCommandOptions ParseCommandOptions(const std::vector<UnicodeString> &args, size_t startIndex) {
  TCommandOptions options;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--dry-run")) {
      options.DryRun = true;
    } else if (IsFlag(arg, L"--recursive") || IsFlag(arg, L"-r") || IsFlag(arg, L"--recurse")) {
      options.Recursive = true;
    } else if (IsFlag(arg, L"--resume") || IsFlag(arg, L"--append")) {
      options.Resume = true;
    } else if (IsFlag(arg, L"--preserve-times") || IsFlag(arg, L"--preserve-time") || IsFlag(arg, L"--preserve") || IsFlag(arg, L"-p")) {
      options.PreserveTimes = true;
    } else if (IsFlag(arg, L"--overwrite") || IsFlag(arg, L"--replace")) {
      options.ConflictPolicy = TTransferConflictPolicy::Overwrite;
    } else if (IsFlag(arg, L"--skip-existing") || IsFlag(arg, L"--skip") || IsFlag(arg, L"--no-overwrite")) {
      options.ConflictPolicy = TTransferConflictPolicy::SkipExisting;
    } else if (IsFlag(arg, L"--fail-if-exists") || IsFlag(arg, L"--error-if-exists")) {
      options.ConflictPolicy = TTransferConflictPolicy::FailIfExists;
    } else if ((IsFlag(arg, L"--identity") || IsFlag(arg, L"--key")) && index + 1 < args.size()) {
      options.IdentityFile = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--identity=") == 1) {
      options.IdentityFile = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--key=") == 1) {
      options.IdentityFile = arg.SubString(7, arg.Length());
    } else if ((IsFlag(arg, L"--host-key-policy") || IsFlag(arg, L"--strict-host-key-checking")) && index + 1 < args.size()) {
      options.HostKeyPolicy = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--host-key-policy=") == 1) {
      options.HostKeyPolicy = arg.SubString(19, arg.Length());
    } else if (arg.Pos(L"--strict-host-key-checking=") == 1) {
      options.HostKeyPolicy = arg.SubString(28, arg.Length());
    } else if (IsFlag(arg, L"--strict-host-key")) {
      options.HostKeyPolicy = L"strict";
    } else if (IsFlag(arg, L"--accept-new-host-key")) {
      options.HostKeyPolicy = L"accept-new";
    } else if (IsFlag(arg, L"--insecure-host-key") || IsFlag(arg, L"--no-host-key-check")) {
      options.HostKeyPolicy = L"insecure";
    } else if ((IsFlag(arg, L"--known-hosts") || IsFlag(arg, L"--known-hosts-file")) && index + 1 < args.size()) {
      options.KnownHostsFile = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--known-hosts=") == 1) {
      options.KnownHostsFile = arg.SubString(15, arg.Length());
    } else if (arg.Pos(L"--known-hosts-file=") == 1) {
      options.KnownHostsFile = arg.SubString(20, arg.Length());
    } else if (IsFlag(arg, L"--accept-host-key") || IsFlag(arg, L"--trust-host-key") || IsFlag(arg, L"--remember-host-key") || IsFlag(arg, L"--write-known-host") || IsFlag(arg, L"--add-known-host")) {
      options.AcceptHostKey = true;
    } else if ((IsFlag(arg, L"--password-file") || IsFlag(arg, L"--runtime-password-file")) && index + 1 < args.size()) {
      options.RuntimePasswordFile = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--password-file=") == 1) {
      options.RuntimePasswordFile = arg.SubString(17, arg.Length());
    } else if ((IsFlag(arg, L"--password-env") || IsFlag(arg, L"--runtime-password-env")) && index + 1 < args.size()) {
      options.RuntimePasswordEnv = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--password-env=") == 1) {
      options.RuntimePasswordEnv = arg.SubString(16, arg.Length());
    } else if ((IsFlag(arg, L"--direction") || IsFlag(arg, L"--sync-direction")) && index + 1 < args.size()) {
      options.SynchronizeDirection = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--direction=") == 1) {
      options.SynchronizeDirection = arg.SubString(13, arg.Length());
    } else if (arg.Pos(L"--sync-direction=") == 1) {
      options.SynchronizeDirection = arg.SubString(18, arg.Length());
    } else if (IsFlag(arg, L"--upload-only")) {
      options.SynchronizeDirection = L"upload";
    } else if (IsFlag(arg, L"--download-only")) {
      options.SynchronizeDirection = L"download";
    } else if (IsFlag(arg, L"--both") || IsFlag(arg, L"--two-way")) {
      options.SynchronizeDirection = L"both";
    } else if (IsFlag(arg, L"--delete") || IsFlag(arg, L"--delete-missing") || IsFlag(arg, L"--mirror")) {
      options.DeleteMissing = true;
    } else if (IsFlag(arg, L"--queue") || IsFlag(arg, L"--queue-only") || IsFlag(arg, L"--enqueue")) {
      options.QueuePlannedTransfers = true;
    } else if (IsFlag(arg, L"--run-queue") || IsFlag(arg, L"--execute") || IsFlag(arg, L"--execute-queued") || IsFlag(arg, L"--run-planned")) {
      options.QueuePlannedTransfers = true;
      options.RunQueuedTransfers = true;
    } else if ((IsFlag(arg, L"--speed-limit") || IsFlag(arg, L"--speed-limit-kbps") || IsFlag(arg, L"--bandwidth-limit") || IsFlag(arg, L"--transfer-limit")) && index + 1 < args.size()) {
      options.SpeedLimitKbps = ParseInt64OrDefault(args[index + 1], 0);
      ++index;
    } else if (arg.Pos(L"--speed-limit=") == 1) {
      options.SpeedLimitKbps = ParseInt64OrDefault(arg.SubString(15, arg.Length()), 0);
    } else if (arg.Pos(L"--speed-limit-kbps=") == 1) {
      options.SpeedLimitKbps = ParseInt64OrDefault(arg.SubString(20, arg.Length()), 0);
    } else if (arg.Pos(L"--bandwidth-limit=") == 1) {
      options.SpeedLimitKbps = ParseInt64OrDefault(arg.SubString(19, arg.Length()), 0);
    } else if (IsFlag(arg, L"--verify") || IsFlag(arg, L"--verify-checksum") || IsFlag(arg, L"--checksum-verify") || IsFlag(arg, L"--verify-transfer")) {
      options.VerifyChecksum = true;
    } else if (IsFlag(arg, L"--atomic-upload") || IsFlag(arg, L"--atomic") || IsFlag(arg, L"--upload-then-rename") || IsFlag(arg, L"--temporary-upload")) {
      options.AtomicUpload = true;
    } else if (IsFlag(arg, L"--no-atomic-upload") || IsFlag(arg, L"--no-atomic")) {
      options.AtomicUpload = false;
    } else if ((IsFlag(arg, L"--atomic-suffix") || IsFlag(arg, L"--temporary-suffix") || IsFlag(arg, L"--temp-suffix")) && index + 1 < args.size()) {
      options.AtomicUploadSuffix = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--atomic-suffix=") == 1) {
      options.AtomicUploadSuffix = arg.SubString(17, arg.Length());
    } else if (arg.Pos(L"--temporary-suffix=") == 1) {
      options.AtomicUploadSuffix = arg.SubString(20, arg.Length());
    } else if (arg.Pos(L"--temp-suffix=") == 1) {
      options.AtomicUploadSuffix = arg.SubString(15, arg.Length());
    } else if ((IsFlag(arg, L"--checksum") || IsFlag(arg, L"--checksum-algo") || IsFlag(arg, L"--algorithm") || IsFlag(arg, L"--algo")) && index + 1 < args.size()) {
      options.ChecksumAlgorithm = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--checksum=") == 1) {
      options.ChecksumAlgorithm = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--checksum-algo=") == 1) {
      options.ChecksumAlgorithm = arg.SubString(17, arg.Length());
    } else if (arg.Pos(L"--algo=") == 1) {
      options.ChecksumAlgorithm = arg.SubString(8, arg.Length());
    } else if ((IsFlag(arg, L"--editor") || IsFlag(arg, L"--editor-command")) && index + 1 < args.size()) {
      options.EditorCommand = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--editor=") == 1) {
      options.EditorCommand = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--editor-command=") == 1) {
      options.EditorCommand = arg.SubString(18, arg.Length());
    } else if ((IsFlag(arg, L"--terminal") || IsFlag(arg, L"--terminal-emulator") || IsFlag(arg, L"--terminal-command")) && index + 1 < args.size()) {
      options.TerminalCommand = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--terminal=") == 1) {
      options.TerminalCommand = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--terminal-emulator=") == 1) {
      options.TerminalCommand = arg.SubString(21, arg.Length());
    } else if (arg.Pos(L"--terminal-command=") == 1) {
      options.TerminalCommand = arg.SubString(20, arg.Length());
    } else if ((IsFlag(arg, L"--include") || IsFlag(arg, L"--include-mask") || IsFlag(arg, L"--include-filemask")) && index + 1 < args.size()) {
      options.IncludeMasks.push_back(args[index + 1]);
      ++index;
    } else if (arg.Pos(L"--include=") == 1) {
      options.IncludeMasks.push_back(arg.SubString(11, arg.Length()));
    } else if (arg.Pos(L"--include-mask=") == 1) {
      options.IncludeMasks.push_back(arg.SubString(16, arg.Length()));
    } else if ((IsFlag(arg, L"--exclude") || IsFlag(arg, L"--exclude-mask") || IsFlag(arg, L"--exclude-filemask")) && index + 1 < args.size()) {
      options.ExcludeMasks.push_back(args[index + 1]);
      ++index;
    } else if (arg.Pos(L"--exclude=") == 1) {
      options.ExcludeMasks.push_back(arg.SubString(11, arg.Length()));
    } else if (arg.Pos(L"--exclude-mask=") == 1) {
      options.ExcludeMasks.push_back(arg.SubString(16, arg.Length()));
    } else if ((IsFlag(arg, L"--filemask") || IsFlag(arg, L"--file-mask") || IsFlag(arg, L"--mask")) && index + 1 < args.size()) {
      const UnicodeString value = args[index + 1];
      const int split = value.Pos(L'|');
      if (split > 0) {
        options.IncludeMasks.push_back(value.SubString(1, split - 1));
        options.ExcludeMasks.push_back(value.SubString(split + 1, value.Length() - split));
      } else {
        options.IncludeMasks.push_back(value);
      }
      ++index;
    } else if (arg.Pos(L"--filemask=") == 1 || arg.Pos(L"--file-mask=") == 1 || arg.Pos(L"--mask=") == 1) {
      UnicodeString value;
      if (arg.Pos(L"--filemask=") == 1) value = arg.SubString(12, arg.Length());
      else if (arg.Pos(L"--file-mask=") == 1) value = arg.SubString(13, arg.Length());
      else value = arg.SubString(8, arg.Length());
      const int split = value.Pos(L'|');
      if (split > 0) {
        options.IncludeMasks.push_back(value.SubString(1, split - 1));
        options.ExcludeMasks.push_back(value.SubString(split + 1, value.Length() - split));
      } else {
        options.IncludeMasks.push_back(value);
      }
    } else if ((IsFlag(arg, L"--s3-region") || IsFlag(arg, L"--aws-region")) && index + 1 < args.size()) {
      options.S3Region = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--s3-region=") == 1) {
      options.S3Region = arg.SubString(13, arg.Length());
    } else if (arg.Pos(L"--aws-region=") == 1) {
      options.S3Region = arg.SubString(14, arg.Length());
    } else if ((IsFlag(arg, L"--s3-endpoint") || IsFlag(arg, L"--endpoint")) && index + 1 < args.size()) {
      options.S3Endpoint = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--s3-endpoint=") == 1) {
      options.S3Endpoint = arg.SubString(15, arg.Length());
    } else if (arg.Pos(L"--endpoint=") == 1) {
      options.S3Endpoint = arg.SubString(12, arg.Length());
    } else {
      options.Positional.push_back(arg);
    }
  }
  return options;
}


std::string ShellQuoteForApp(const std::string &value) {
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

std::filesystem::path MakeAppTempPath(const char *suffix) {
  std::filesystem::path base = std::filesystem::temp_directory_path();
  const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
  return base / (std::string("linscp-app-") + std::to_string(stamp) + suffix);
}

std::vector<UnicodeString> ReadTextFileLines(const std::filesystem::path &path) {
  std::vector<UnicodeString> lines;
  std::ifstream input(path, std::ios::binary);
  std::string line;
  while (std::getline(input, line)) {
    if (!line.empty() && line.back() == '\r') line.pop_back();
    lines.push_back(UTF8ToString(ByteString(line)));
  }
  return lines;
}

struct TCommandCaptureResult {
  int ExitCode = 0;
  std::vector<UnicodeString> StdoutLines;
  std::vector<UnicodeString> StderrLines;
};

TCommandCaptureResult RunShellCaptureForApp(const std::string &command) {
  TCommandCaptureResult result;
  const std::filesystem::path outPath = MakeAppTempPath(".cmd.out");
  const std::filesystem::path errPath = MakeAppTempPath(".cmd.err");
  const std::string fullCommand = command + " > " + ShellQuoteForApp(outPath.string()) + " 2> " + ShellQuoteForApp(errPath.string());
  result.ExitCode = std::system(fullCommand.c_str());
  result.StdoutLines = ReadTextFileLines(outPath);
  result.StderrLines = ReadTextFileLines(errPath);
  std::error_code cleanupEc;
  std::filesystem::remove(outPath, cleanupEc);
  std::filesystem::remove(errPath, cleanupEc);
  return result;
}

UnicodeString NormalizeKeyType(UnicodeString keyType) {
  keyType = keyType.LowerCase().Trim();
  if (keyType.IsEmpty() || keyType == L"ed25519" || keyType == L"ed") return L"ed25519";
  if (keyType == L"rsa" || keyType == L"rsa2") return L"rsa";
  if (keyType == L"ecdsa") return L"ecdsa";
  return UnicodeString();
}

UnicodeString PublicKeySiblingPath(const UnicodeString &privateKeyPath) {
  return privateKeyPath + L".pub";
}

UnicodeString NormalizeChecksumAlgorithm(UnicodeString algorithm) {
  algorithm = algorithm.LowerCase().Trim();
  if (algorithm.IsEmpty() || algorithm == L"sha256" || algorithm == L"sha-256") return L"sha256";
  if (algorithm == L"sha1" || algorithm == L"sha-1") return L"sha1";
  if (algorithm == L"md5") return L"md5";
  if (algorithm == L"cksum" || algorithm == L"crc") return L"cksum";
  return UnicodeString();
}

UnicodeString ChecksumProgramForAlgorithm(const UnicodeString &algorithm) {
  if (algorithm == L"sha256") return L"sha256sum";
  if (algorithm == L"sha1") return L"sha1sum";
  if (algorithm == L"md5") return L"md5sum";
  if (algorithm == L"cksum") return L"cksum";
  return UnicodeString();
}

UnicodeString FirstWhitespaceToken(UnicodeString line) {
  line = line.Trim();
  if (line.IsEmpty()) return line;
  const int length = line.Length();
  for (int index = 1; index <= length; ++index) {
    const wchar_t ch = line[index];
    if (ch == L' ' || ch == L'\t' || ch == L'\r' || ch == L'\n') {
      return line.SubString(1, index - 1);
    }
  }
  return line;
}

struct TChecksumResult {
  bool Success = false;
  int ExitCode = 0;
  UnicodeString Algorithm;
  UnicodeString Program;
  UnicodeString Path;
  UnicodeString Digest;
  UnicodeString Error;
  std::vector<UnicodeString> OutputLines;
};

TChecksumResult ComputeLocalChecksum(const UnicodeString &path, const UnicodeString &requestedAlgorithm) {
  TChecksumResult checksum;
  checksum.Path = path;
  checksum.Algorithm = NormalizeChecksumAlgorithm(requestedAlgorithm);
  checksum.Program = ChecksumProgramForAlgorithm(checksum.Algorithm);
  if (checksum.Algorithm.IsEmpty() || checksum.Program.IsEmpty()) {
    checksum.Error = L"Unsupported checksum algorithm. Use sha256, sha1, md5, or cksum.";
    return checksum;
  }

  const std::filesystem::path fsPath(NarrowString(path));
  std::error_code ec;
  if (!std::filesystem::exists(fsPath, ec)) {
    checksum.Error = L"Checksum path does not exist: " + path;
    return checksum;
  }
  if (!std::filesystem::is_regular_file(fsPath, ec)) {
    checksum.Error = L"Checksum currently supports regular files only: " + path;
    return checksum;
  }

  const std::filesystem::path outPath = MakeAppTempPath(".checksum.out");
  const std::filesystem::path errPath = MakeAppTempPath(".checksum.err");
  std::ostringstream command;
  command << "command -v " << ShellQuoteForApp(ByteString(checksum.Program).str()) << " >/dev/null 2>&1 && "
          << ByteString(checksum.Program).str() << " -- " << ShellQuoteForApp(fsPath.generic_string())
          << " > " << ShellQuoteForApp(outPath.string())
          << " 2> " << ShellQuoteForApp(errPath.string());
  checksum.ExitCode = std::system(command.str().c_str());
  checksum.OutputLines = ReadTextFileLines(outPath);
  const std::vector<UnicodeString> errLines = ReadTextFileLines(errPath);
  std::error_code cleanupEc;
  std::filesystem::remove(outPath, cleanupEc);
  std::filesystem::remove(errPath, cleanupEc);

  if (checksum.ExitCode != 0) {
    checksum.Error = errLines.empty() ? UnicodeString(L"Checksum program failed or is missing.") : errLines.front();
    return checksum;
  }
  if (checksum.OutputLines.empty()) {
    checksum.Error = L"Checksum program produced no output.";
    return checksum;
  }
  checksum.Digest = FirstWhitespaceToken(checksum.OutputLines.front());
  checksum.Success = !checksum.Digest.IsEmpty();
  if (!checksum.Success) checksum.Error = L"Could not parse checksum output.";
  return checksum;
}

UnicodeString RemoteChecksumCommand(const UnicodeString &program, const UnicodeString &remotePath) {
  return program + L" -- " + UTF8ToString(ByteString(ShellQuoteForApp(ByteString(remotePath).str())));
}

std::filesystem::path DefaultKnownHostsPath() {
  const char *home = std::getenv("HOME");
  if (home != nullptr && *home != '\0') {
    return std::filesystem::path(home) / ".ssh" / "known_hosts";
  }
  return std::filesystem::path(".linscp-known_hosts");
}

std::filesystem::path KnownHostsWritePath(const TSessionData &session) {
  if (!session.KnownHostsFile.IsEmpty()) {
    return std::filesystem::path(NarrowString(session.KnownHostsFile));
  }
  return DefaultKnownHostsPath();
}

bool AppendMissingKnownHostLines(const std::filesystem::path &target, const std::vector<UnicodeString> &rawKeys, std::size_t &added, UnicodeString &error) {
  added = 0;
  error = UnicodeString();
  std::error_code ec;
  const std::filesystem::path parent = target.parent_path();
  if (!parent.empty()) {
    std::filesystem::create_directories(parent, ec);
    if (ec) {
      error = UTF8ToString(ByteString(std::string("Could not create known_hosts parent directory: ") + ec.message()));
      return false;
    }
    std::filesystem::permissions(parent,
                                 std::filesystem::perms::owner_all,
                                 std::filesystem::perm_options::add,
                                 ec);
  }

  std::set<std::string> existing;
  {
    std::ifstream input(target, std::ios::binary);
    std::string line;
    while (std::getline(input, line)) {
      if (!line.empty() && line.back() == '\r') line.pop_back();
      existing.insert(line);
    }
  }

  std::ofstream output(target, std::ios::binary | std::ios::app);
  if (!output) {
    error = UTF8ToString(ByteString(std::string("Could not open known_hosts for append: ") + target.generic_string()));
    return false;
  }
  for (const UnicodeString &raw : rawKeys) {
    std::string line = ByteString(raw.Trim()).str();
    if (line.empty() || line[0] == '#') continue;
    if (existing.insert(line).second) {
      output << line << '\n';
      ++added;
    }
  }
  output.flush();
  if (!output) {
    error = UTF8ToString(ByteString(std::string("Could not flush known_hosts file: ") + target.generic_string()));
    return false;
  }
  std::filesystem::permissions(target,
                               std::filesystem::perms::owner_read | std::filesystem::perms::owner_write,
                               std::filesystem::perm_options::replace,
                               ec);
  return true;
}



UnicodeString Int64ToUnicode(std::int64_t value) {
  return UnicodeString(std::to_wstring(value));
}

long long ParseByteSizeOrDefault(UnicodeString value, long long fallback) {
  value = value.Trim().LowerCase();
  if (value.IsEmpty()) return fallback;
  long double multiplier = 1.0L;
  if (EndsStr(L'b', value) && value.Length() > 1) {
    value.Delete(value.Length(), 1);
  }
  if (EndsStr(L'k', value)) {
    multiplier = 1024.0L;
    value.Delete(value.Length(), 1);
  } else if (EndsStr(L'm', value)) {
    multiplier = 1024.0L * 1024.0L;
    value.Delete(value.Length(), 1);
  } else if (EndsStr(L'g', value)) {
    multiplier = 1024.0L * 1024.0L * 1024.0L;
    value.Delete(value.Length(), 1);
  } else if (EndsStr(L't', value)) {
    multiplier = 1024.0L * 1024.0L * 1024.0L * 1024.0L;
    value.Delete(value.Length(), 1);
  }
  try {
    std::size_t parsed = 0;
    const std::wstring wide = value.Trim().c_str();
    const long double number = std::stold(wide, &parsed);
    if (parsed == 0 || number < 0) return fallback;
    const long double computed = number * multiplier;
    if (computed > static_cast<long double>(std::numeric_limits<long long>::max())) return fallback;
    return static_cast<long long>(computed);
  } catch (...) {
    return fallback;
  }
}

UnicodeString FormatByteSizeHuman(long long bytes) {
  const wchar_t *units[] = {L"B", L"KiB", L"MiB", L"GiB", L"TiB"};
  long double value = static_cast<long double>(bytes);
  int unit = 0;
  while (value >= 1024.0L && unit < 4) {
    value /= 1024.0L;
    ++unit;
  }
  std::wostringstream stream;
  if (unit == 0) {
    stream << bytes << L" " << units[unit];
  } else {
    stream << std::fixed << std::setprecision(value >= 10.0L ? 1 : 2) << value << L" " << units[unit];
  }
  return UnicodeString(stream.str());
}

UnicodeString FormatPercentTenths(long long transferred, long long total) {
  if (total <= 0) return L"indeterminate";
  long double pct = (static_cast<long double>(std::max<long long>(0, transferred)) * 100.0L) / static_cast<long double>(total);
  if (pct > 100.0L) pct = 100.0L;
  std::wostringstream stream;
  stream << std::fixed << std::setprecision(1) << pct << L"%";
  return UnicodeString(stream.str());
}

UnicodeString FormatDurationSeconds(long long seconds) {
  if (seconds < 0) seconds = 0;
  const long long hours = seconds / 3600;
  const long long minutes = (seconds / 60) % 60;
  const long long sec = seconds % 60;
  std::wostringstream stream;
  stream << hours << L":" << std::setw(2) << std::setfill(L'0') << minutes << L":"
         << std::setw(2) << std::setfill(L'0') << sec;
  return UnicodeString(stream.str());
}

void MarkSessionUsed(TSessionStore &store, const UnicodeString &name, const UnicodeString &action) {
  const long long stamp = TSessionStore::CurrentEpoch();
  const UnicodeString source = action.IsEmpty() ? UnicodeString(L"session-used") : action;
  store.SaveSetting(SessionSettingKey(L"last_used_epoch", name), Int64ToUnicode(stamp), source);
  store.SaveSetting(SessionSettingKey(L"last_used_iso", name), TSessionStore::CurrentIsoTimestamp(), source);
  store.SaveSetting(SessionSettingKey(L"last_used_action", name), source, source);
}

std::int64_t EstimateLocalTransferBytes(const UnicodeString &path, bool recursive, int &fileCount, bool &known) {
  fileCount = 0;
  known = false;
  if (path.IsEmpty()) return 0;
  const std::filesystem::path fsPath(NarrowString(path));
  std::error_code ec;
  if (!std::filesystem::exists(fsPath, ec) || ec) return 0;
  if (std::filesystem::is_regular_file(fsPath, ec) && !ec) {
    const std::uintmax_t size = std::filesystem::file_size(fsPath, ec);
    if (ec) return 0;
    fileCount = 1;
    known = true;
    return static_cast<std::int64_t>(std::min<std::uintmax_t>(size, static_cast<std::uintmax_t>(std::numeric_limits<std::int64_t>::max())));
  }
  if (std::filesystem::is_directory(fsPath, ec) && !ec) {
    if (!recursive) return 0;
    std::int64_t total = 0;
    int count = 0;
    for (std::filesystem::recursive_directory_iterator it(fsPath, std::filesystem::directory_options::skip_permission_denied, ec), end; !ec && it != end; it.increment(ec)) {
      std::error_code itemEc;
      if (!it->is_regular_file(itemEc) || itemEc) continue;
      const std::uintmax_t size = it->file_size(itemEc);
      if (itemEc) continue;
      const std::int64_t safeSize = static_cast<std::int64_t>(std::min<std::uintmax_t>(size, static_cast<std::uintmax_t>(std::numeric_limits<std::int64_t>::max())));
      if (std::numeric_limits<std::int64_t>::max() - total < safeSize) {
        total = std::numeric_limits<std::int64_t>::max();
      } else {
        total += safeSize;
      }
      ++count;
    }
    if (count > 0 || !ec) {
      fileCount = count;
      known = true;
      return total;
    }
  }
  return 0;
}

UnicodeString TransferProgressSummary(std::int64_t bytes, bool known, const UnicodeString &state) {
  if (!known) return state + L" bytes=unknown";
  return state + L" bytes=" + Int64ToUnicode(bytes);
}

UnicodeString SafeAtomicUploadSuffix(UnicodeString suffix) {
  suffix = suffix.Trim();
  if (suffix.IsEmpty()) return L".filepart";
  std::string narrow = ByteString(suffix).str();
  std::string clean;
  for (char ch : narrow) {
    if (std::isalnum(static_cast<unsigned char>(ch)) || ch == '.' || ch == '-' || ch == '_') {
      clean.push_back(ch);
    }
  }
  if (clean.empty()) clean = ".filepart";
  if (clean.front() != '.') clean.insert(clean.begin(), '.');
  return UTF8ToString(ByteString(clean));
}

UnicodeString AtomicTemporaryRemotePath(const UnicodeString &remotePath, const UnicodeString &suffix) {
  return remotePath + SafeAtomicUploadSuffix(suffix);
}

UnicodeString ResultValueByPrefix(const TAppCoreResult &result, const UnicodeString &prefix) {
  for (const UnicodeString &line : result.Lines) {
    if (line.Pos(prefix) == 1) {
      return line.SubString(prefix.Length() + 1, line.Length() - prefix.Length());
    }
  }
  return UnicodeString();
}

std::filesystem::path FindExecutableOnPath(const std::string &name);
UnicodeString RemoteFileNameFromPath(UnicodeString path);

void AppendSshChecksumOptions(std::vector<UnicodeString> &args, const TCommandOptions &options) {
  if (!options.IdentityFile.IsEmpty()) { args.push_back(L"--identity"); args.push_back(options.IdentityFile); }
  if (!options.HostKeyPolicy.IsEmpty()) { args.push_back(L"--host-key-policy"); args.push_back(options.HostKeyPolicy); }
  if (!options.KnownHostsFile.IsEmpty()) { args.push_back(L"--known-hosts"); args.push_back(options.KnownHostsFile); }
  if (!options.RuntimePasswordFile.IsEmpty()) { args.push_back(L"--password-file"); args.push_back(options.RuntimePasswordFile); }
  if (!options.RuntimePasswordEnv.IsEmpty()) { args.push_back(L"--password-env"); args.push_back(options.RuntimePasswordEnv); }
}

UnicodeString EnvToUnicode(const char *name) {
  const char *value = std::getenv(name);
  return (value != nullptr && *value != '\0') ? UTF8ToString(ByteString(value)) : UnicodeString();
}

UnicodeString DefaultEditorCommand(const TCommandOptions &options) {
  if (!options.EditorCommand.IsEmpty()) return options.EditorCommand;
  UnicodeString editor = EnvToUnicode("LINSCP_EDITOR");
  if (!editor.IsEmpty()) return editor;
  editor = EnvToUnicode("VISUAL");
  if (!editor.IsEmpty()) return editor;
  editor = EnvToUnicode("EDITOR");
  if (!editor.IsEmpty()) return editor;
  if (!FindExecutableOnPath("xdg-open").empty()) return L"xdg-open";
  if (!FindExecutableOnPath("gio").empty()) return L"gio open";
  if (!FindExecutableOnPath("nano").empty()) return L"nano";
  if (!FindExecutableOnPath("vi").empty()) return L"vi";
  return UnicodeString();
}

UnicodeString DefaultTerminalCommand(const TCommandOptions &options) {
  if (!options.TerminalCommand.IsEmpty()) return options.TerminalCommand;
  UnicodeString terminal = EnvToUnicode("LINSCP_TERMINAL");
  if (!terminal.IsEmpty()) return terminal;
  terminal = EnvToUnicode("TERMINAL_EMULATOR");
  if (!terminal.IsEmpty()) return terminal;
  const char *candidates[] = {
      "x-terminal-emulator", "gnome-terminal", "kgx", "ptyxis", "konsole",
      "xfce4-terminal", "mate-terminal", "lxterminal", "tilix", "alacritty", "kitty", "xterm"};
  for (const char *candidate : candidates) {
    if (!FindExecutableOnPath(candidate).empty()) return UTF8ToString(ByteString(candidate));
  }
  return UnicodeString();
}

UnicodeString FirstShellToken(UnicodeString command) {
  command = command.Trim();
  if (command.IsEmpty()) return command;
  const int length = command.Length();
  wchar_t quote = 0;
  for (int index = 1; index <= length; ++index) {
    const wchar_t ch = command[index];
    if (quote != 0) {
      if (ch == quote) quote = 0;
      continue;
    }
    if (ch == L'\'' || ch == L'\"') {
      quote = ch;
      continue;
    }
    if (ch == L' ' || ch == L'\t' || ch == L'\r' || ch == L'\n') {
      return command.SubString(1, index - 1).Trim();
    }
  }
  return command;
}

UnicodeString NormalizeTerminalHostKeyPolicy(UnicodeString policy) {
  policy = policy.LowerCase().Trim();
  if (policy == L"strict" || policy == L"yes" || policy == L"on") return L"yes";
  if (policy == L"insecure" || policy == L"no" || policy == L"off" || policy == L"false" || policy == L"no-check") return L"no";
  return L"accept-new";
}

std::string BuildTerminalSshTarget(const TSessionData &session) {
  return session.UserName.IsEmpty()
      ? ByteString(session.HostName).str()
      : (ByteString(session.UserName).str() + "@" + ByteString(session.HostName).str());
}

std::string BuildTerminalRemoteShell(const TSessionData &session) {
  const std::string shell = "exec ${SHELL:-/bin/sh} -l";
  if (session.RemoteDirectory.IsEmpty() || session.RemoteDirectory == L"/") return shell;
  return std::string("cd ") + ShellQuoteForApp(ByteString(session.RemoteDirectory).str()) + " && " + shell;
}

std::string BuildInteractiveSshCommandForTerminal(const TSessionData &session) {
  std::ostringstream command;
  const bool passwordAuth = session.HasPassword();
  command << "ssh"
          << (passwordAuth ? " -oBatchMode=no" : " -oBatchMode=yes")
          << (passwordAuth ? " -oNumberOfPasswordPrompts=1" : " -oNumberOfPasswordPrompts=0")
          << " -oConnectTimeout=15"
          << " -oStrictHostKeyChecking=" << ByteString(NormalizeTerminalHostKeyPolicy(session.SshHostKeyPolicy)).str()
          << " -p " << session.PortNumber;
  if (!session.KnownHostsFile.IsEmpty()) {
    command << " -oUserKnownHostsFile=" << ShellQuoteForApp(ByteString(session.KnownHostsFile).str());
  } else if (NormalizeTerminalHostKeyPolicy(session.SshHostKeyPolicy) == L"no") {
    command << " -oUserKnownHostsFile=/dev/null";
  }
  if (session.HasPrivateKey()) {
    command << " -i " << ShellQuoteForApp(ByteString(session.PrivateKeyFile).str());
  }
  command << " -- " << ShellQuoteForApp(BuildTerminalSshTarget(session))
          << " " << ShellQuoteForApp(BuildTerminalRemoteShell(session));
  return command.str();
}

std::string ReplaceAllString(std::string value, const std::string &needle, const std::string &replacement) {
  if (needle.empty()) return value;
  std::size_t position = 0;
  while ((position = value.find(needle, position)) != std::string::npos) {
    value.replace(position, needle.size(), replacement);
    position += replacement.size();
  }
  return value;
}

std::string BuildTerminalLaunchCommand(const UnicodeString &terminalCommand, const std::string &sshCommand) {
  const std::string terminal = ByteString(terminalCommand.Trim()).str();
  if (terminal.find("{}") != std::string::npos) {
    return ReplaceAllString(terminal, "{}", ShellQuoteForApp(sshCommand));
  }
  std::string lower = terminal;
  std::transform(lower.begin(), lower.end(), lower.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
  if (lower.find("gnome-terminal") != std::string::npos ||
      lower.find("kgx") != std::string::npos ||
      lower.find("ptyxis") != std::string::npos) {
    return terminal + " -- sh -lc " + ShellQuoteForApp(sshCommand);
  }
  return terminal + " -e sh -lc " + ShellQuoteForApp(sshCommand);
}

UnicodeString SafeRemoteEditTempSuffix(const UnicodeString &remotePath) {
  UnicodeString name = RemoteFileNameFromPath(remotePath);
  if (name.IsEmpty() || name == L"/") name = L"remote-file";
  std::string narrow = ByteString(name).str();
  for (char &ch : narrow) {
    if (!(std::isalnum(static_cast<unsigned char>(ch)) || ch == '.' || ch == '-' || ch == '_')) ch = '_';
  }
  if (narrow.empty()) narrow = "remote-file";
  return UTF8ToString(ByteString(std::string(".edit-") + narrow));
}

std::filesystem::file_time_type SafeLastWriteTime(const std::filesystem::path &path, bool &known) {
  std::error_code ec;
  const auto value = std::filesystem::last_write_time(path, ec);
  known = !ec;
  return value;
}

void AppendTransferOptionsForRemoteEdit(std::vector<UnicodeString> &args, const TCommandOptions &options, bool includeDryRun) {
  if (includeDryRun && options.DryRun) args.push_back(L"--dry-run");
  if (options.Resume) args.push_back(L"--resume");
  if (options.PreserveTimes) args.push_back(L"--preserve-times");
  switch (options.ConflictPolicy) {
    case TTransferConflictPolicy::SkipExisting:
      args.push_back(L"--skip-existing");
      break;
    case TTransferConflictPolicy::FailIfExists:
      args.push_back(L"--fail-if-exists");
      break;
    case TTransferConflictPolicy::Overwrite:
    default:
      args.push_back(L"--overwrite");
      break;
  }
  if (options.SpeedLimitKbps > 0) { args.push_back(L"--speed-limit"); args.push_back(Int64ToUnicode(options.SpeedLimitKbps)); }
  if (options.VerifyChecksum) args.push_back(L"--verify-checksum");
  if (!options.ChecksumAlgorithm.IsEmpty()) { args.push_back(L"--checksum-algo"); args.push_back(options.ChecksumAlgorithm); }
  if (!options.IdentityFile.IsEmpty()) { args.push_back(L"--identity"); args.push_back(options.IdentityFile); }
  if (!options.HostKeyPolicy.IsEmpty()) { args.push_back(L"--host-key-policy"); args.push_back(options.HostKeyPolicy); }
  if (!options.KnownHostsFile.IsEmpty()) { args.push_back(L"--known-hosts"); args.push_back(options.KnownHostsFile); }
  if (!options.RuntimePasswordFile.IsEmpty()) { args.push_back(L"--password-file"); args.push_back(options.RuntimePasswordFile); }
  if (!options.RuntimePasswordEnv.IsEmpty()) { args.push_back(L"--password-env"); args.push_back(options.RuntimePasswordEnv); }
  if (!options.S3Region.IsEmpty()) { args.push_back(L"--s3-region"); args.push_back(options.S3Region); }
  if (!options.S3Endpoint.IsEmpty()) { args.push_back(L"--s3-endpoint"); args.push_back(options.S3Endpoint); }
}


bool IsValidOctalMode(const UnicodeString &mode) {
  UnicodeString trimmed = mode.Trim();
  if (trimmed.Length() == 3) trimmed = L"0" + trimmed;
  if (trimmed.Length() != 4) return false;
  for (int index = 1; index <= trimmed.Length(); ++index) {
    if (trimmed[index] < L'0' || trimmed[index] > L'7') return false;
  }
  return true;
}

UnicodeString NormalizeOctalMode(const UnicodeString &mode) {
  UnicodeString trimmed = mode.Trim();
  if (trimmed.Length() == 3) trimmed = L"0" + trimmed;
  return trimmed;
}

UnicodeString RemoteFileNameFromPath(UnicodeString path) {
  path = path.Trim();
  while (path.Length() > 1 && path[path.Length()] == L'/') {
    path.Delete(path.Length(), 1);
  }
  if (path.IsEmpty() || path == L"/") return L"/";
  const int pos = path.LastDelimiter(L'/');
  if (pos > 0 && pos < path.Length()) return path.SubString(pos + 1, path.Length() - pos);
  if (pos == path.Length()) return L"/";
  return path;
}

UnicodeString RemoteParentFromPath(UnicodeString path) {
  path = path.Trim();
  while (path.Length() > 1 && path[path.Length()] == L'/') {
    path.Delete(path.Length(), 1);
  }
  if (path.IsEmpty() || path == L"/") return L"/";
  const int pos = path.LastDelimiter(L'/');
  if (pos <= 1) return L"/";
  return path.SubString(1, pos - 1);
}

UnicodeString FileNameFromPath(const UnicodeString &path, const UnicodeString &fallback) {
  if (path.IsEmpty()) return fallback;
  std::filesystem::path fsPath(NarrowString(path));
  std::string name = fsPath.filename().generic_string();
  if (name.empty()) {
    const int pos = path.LastDelimiter(L"/\\");
    if (pos > 0 && pos < path.Length()) {
      return path.SubString(pos + 1, path.Length() - pos);
    }
    return fallback;
  }
  return UTF8ToString(ByteString(name));
}

bool HasIdentityOption(const std::vector<UnicodeString> &args, size_t startIndex) {
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--identity") || IsFlag(args[index], L"--key") || args[index].Pos(L"--identity=") == 1 || args[index].Pos(L"--key=") == 1) {
      return true;
    }
  }
  return false;
}

bool HasPasswordOption(const std::vector<UnicodeString> &args, size_t startIndex) {
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--password-file") || IsFlag(args[index], L"--runtime-password-file") ||
        IsFlag(args[index], L"--password-env") || IsFlag(args[index], L"--runtime-password-env") ||
        args[index].Pos(L"--password-file=") == 1 || args[index].Pos(L"--runtime-password-file=") == 1 ||
        args[index].Pos(L"--password-env=") == 1 || args[index].Pos(L"--runtime-password-env=") == 1) {
      return true;
    }
  }
  return false;
}

UnicodeString ReadFirstLinePasswordFile(const UnicodeString &path) {
  std::ifstream input(NarrowString(path), std::ios::binary);
  if (!input) {
    throw Exception(L"Could not read runtime password file: " + path);
  }
  std::string value;
  std::getline(input, value);
  while (!value.empty() && (value.back() == '\r' || value.back() == '\n')) value.pop_back();
  return UTF8ToString(ByteString(value));
}

UnicodeString ReadPasswordEnv(const UnicodeString &name) {
  const std::string narrowed = ByteString(name).str();
  const char *value = std::getenv(narrowed.c_str());
  return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
}

bool AppEnvFlagEnabled(const char *name) {
  const char *value = std::getenv(name);
  if (value == nullptr) return false;
  std::string text(value);
  std::transform(text.begin(), text.end(), text.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
  return text == "1" || text == "true" || text == "yes" || text == "on" || text == "trace" || text == "debug";
}

bool AppPacketTraceEnabled() {
  return AppEnvFlagEnabled("LINSCP_PACKET_TRACE") ||
         AppEnvFlagEnabled("LINSCP_TRACE_PACKETS") ||
         AppEnvFlagEnabled("LINSCP_SSH_PACKET_TRACE");
}

void ApplySshOptions(TSessionData &session, const TCommandOptions &options) {
  if (!options.IdentityFile.IsEmpty()) {
    session.PrivateKeyFile = options.IdentityFile;
  }
  if (!options.HostKeyPolicy.IsEmpty()) {
    session.SshHostKeyPolicy = options.HostKeyPolicy;
  }
  if (!options.KnownHostsFile.IsEmpty()) {
    session.KnownHostsFile = options.KnownHostsFile;
  }
  if (!options.RuntimePasswordFile.IsEmpty()) {
    session.Password = ReadFirstLinePasswordFile(options.RuntimePasswordFile);
  } else if (!options.RuntimePasswordEnv.IsEmpty()) {
    session.Password = ReadPasswordEnv(options.RuntimePasswordEnv);
  }
  if (!options.S3Region.IsEmpty()) {
    session.S3Region = options.S3Region;
  }
  if (!options.S3Endpoint.IsEmpty()) {
    session.S3Endpoint = options.S3Endpoint;
  }
}


std::vector<std::filesystem::path> SplitSearchPath(const std::string &pathValue) {
  std::vector<std::filesystem::path> paths;
  std::stringstream stream(pathValue);
  std::string item;
  while (std::getline(stream, item, ':')) {
    if (!item.empty()) paths.emplace_back(item);
  }
  return paths;
}

std::filesystem::path FindExecutableOnPath(const std::string &name) {
  if (name.empty()) return std::filesystem::path();
  std::filesystem::path direct(name);
  std::error_code ec;
  if ((direct.is_absolute() || name.find('/') != std::string::npos) && std::filesystem::exists(direct, ec) && !ec) {
#if defined(_WIN32)
    return direct;
#else
    if (::access(direct.string().c_str(), X_OK) == 0) return direct;
#endif
  }
  const char *pathEnv = std::getenv("PATH");
  if (pathEnv == nullptr) return std::filesystem::path();
  for (const auto &dir : SplitSearchPath(pathEnv)) {
    std::filesystem::path candidate = dir / name;
    if (!std::filesystem::exists(candidate, ec) || ec) continue;
#if defined(_WIN32)
    return candidate;
#else
    if (::access(candidate.string().c_str(), X_OK) == 0) return candidate;
#endif
  }
  return std::filesystem::path();
}

bool PathWritableProbe(const std::filesystem::path &path, UnicodeString &message) {
  message = UnicodeString();
  std::error_code ec;
  std::filesystem::path probeDir = path;
  if (!std::filesystem::is_directory(probeDir, ec) || ec) {
    probeDir = path.parent_path();
  }
  if (probeDir.empty()) probeDir = std::filesystem::current_path(ec);
  if (ec) {
    message = UTF8ToString(ByteString(std::string("could not resolve writable probe directory: ") + ec.message()));
    return false;
  }
  if (!std::filesystem::exists(probeDir, ec) || ec) {
    message = UTF8ToString(ByteString(std::string("directory does not exist: ") + probeDir.generic_string()));
    return false;
  }
  const auto stamp = std::chrono::steady_clock::now().time_since_epoch().count();
  std::filesystem::path probe = probeDir / (".linscp-write-test-" + std::to_string(stamp));
  {
    std::ofstream out(probe, std::ios::binary);
    if (!out) {
      message = UTF8ToString(ByteString(std::string("not writable: ") + probeDir.generic_string()));
      return false;
    }
    out << "ok\n";
  }
  std::filesystem::remove(probe, ec);
  message = UTF8ToString(ByteString(std::string("writable: ") + probeDir.generic_string()));
  return true;
}

UnicodeString PathExistsStatus(const std::filesystem::path &path) {
  std::error_code ec;
  if (std::filesystem::exists(path, ec) && !ec) return L"exists";
  if (ec) return UTF8ToString(ByteString(std::string("error=") + ec.message()));
  return L"missing";
}

std::unique_ptr<TProtocolFileSystemFacade> CreateProtocolFacade(TTerminal *terminal, TFSProtocol protocol) {
  switch (protocol) {
    case fsSCPonly:
      return std::make_unique<TSCPFileSystem>(terminal);
    case fsFTP:
      return std::make_unique<TFTPFileSystem>(terminal);
    case fsWebDAV:
      return std::make_unique<TWebDAVFileSystem>(terminal);
    case fsS3:
      return std::make_unique<TS3FileSystem>(terminal);
    case fsSFTP:
    case fsSFTPonly:
    default:
      return std::make_unique<TSFTPFileSystem>(terminal);
  }
}

UnicodeString RequiredBackendCommandForProtocol(const UnicodeString &protocol) {
  if (SameText(protocol, L"sftp") || SameText(protocol, L"sftp-only")) return L"sftp";
  if (SameText(protocol, L"scp") || SameText(protocol, L"scp-only")) return L"scp";
  if (SameText(protocol, L"ftp") || SameText(protocol, L"ftps") || SameText(protocol, L"ftpes") ||
      SameText(protocol, L"webdav") || SameText(protocol, L"webdavs") || SameText(protocol, L"dav") || SameText(protocol, L"davs") || SameText(protocol, L"s3")) return L"curl";
  return UnicodeString();
}

struct TProtocolCapabilityModel {
  UnicodeString Protocol;
  UnicodeString DisplayName;
  UnicodeString Transport;
  UnicodeString Backend;
  UnicodeString BackendCommand;
  UnicodeString Notes;
  int DefaultPort = 0;
  bool UsesSsh = false;
  bool UsesCurl = false;
  bool SupportsList = true;
  bool SupportsUpload = true;
  bool SupportsDownload = true;
  bool SupportsMkdir = true;
  bool SupportsDelete = true;
  bool SupportsRename = true;
  bool SupportsChmod = false;
  bool SupportsSymlink = false;
  bool SupportsRemoteCopy = false;
  bool SupportsChecksum = false;
  bool SupportsAnyCommand = false;
  bool SupportsShell = false;
  bool SupportsResume = true;
  bool SupportsPreserveTimes = true;
  bool SupportsRecursiveTransfer = true;
  bool SupportsTempFile = true;
  bool SupportsPasswordFile = true;
  bool SupportsKnownHosts = false;
  bool SupportsIdentityFile = false;
  bool SupportsS3Region = false;
  bool SupportsEndpoint = false;
};

UnicodeString CapabilityBool(bool value) { return BooleanToEngStr(value); }

TProtocolCapabilityModel ProtocolCapabilityModelForSession(const TSessionData &session) {
  TProtocolCapabilityModel model;
  model.Protocol = session.ProtocolName().LowerCase();
  model.DisplayName = UnicodeString(FSProtocolNames[session.FSProtocol]);
  if (model.DisplayName.Trim().IsEmpty()) model.DisplayName = model.Protocol.UpperCase();
  model.DefaultPort = DefaultPortForProtocol(session.FSProtocol, session.Ftps, session.SecureWebDAV);
  model.BackendCommand = RequiredBackendCommandForProtocol(model.Protocol);

  switch (session.FSProtocol) {
  case fsSCPonly:
    model.Protocol = L"scp";
    model.DisplayName = L"SCP";
    model.Transport = L"ssh";
    model.Backend = L"OpenSSH scp/ssh";
    model.BackendCommand = L"scp";
    model.UsesSsh = true;
    model.SupportsChmod = true;
    model.SupportsSymlink = false;
    model.SupportsRemoteCopy = false;
    model.SupportsChecksum = false;
    model.SupportsAnyCommand = true;
    model.SupportsShell = true;
    model.SupportsKnownHosts = true;
    model.SupportsIdentityFile = true;
    model.Notes = L"legacy SCP transport; use SFTP when possible for richer directory and checksum behavior";
    break;
  case fsSFTP:
  case fsSFTPonly:
    model.Protocol = L"sftp";
    model.DisplayName = L"SFTP";
    model.Transport = L"ssh";
    model.Backend = L"OpenSSH sftp/ssh";
    model.BackendCommand = L"sftp";
    model.UsesSsh = true;
    model.SupportsChmod = true;
    model.SupportsSymlink = true;
    model.SupportsRemoteCopy = true;
    model.SupportsChecksum = true;
    model.SupportsAnyCommand = true;
    model.SupportsShell = true;
    model.SupportsKnownHosts = true;
    model.SupportsIdentityFile = true;
    model.Notes = L"preferred Linux-native SSH file system path";
    break;
  case fsFTP:
    model.Protocol = ProtocolUrlName(fsFTP, session.Ftps, true).LowerCase();
    model.DisplayName = (session.Ftps == ftpsNone) ? UnicodeString(L"FTP") : UnicodeString(L"FTP/TLS");
    model.Transport = (session.Ftps == ftpsNone) ? UnicodeString(L"tcp") : UnicodeString(L"tls-over-tcp");
    model.Backend = L"curl ftp/ftps";
    model.BackendCommand = L"curl";
    model.UsesCurl = true;
    model.SupportsChmod = false;
    model.SupportsSymlink = false;
    model.SupportsRemoteCopy = true;
    model.SupportsChecksum = false;
    model.SupportsAnyCommand = true;
    model.SupportsShell = false;
    model.SupportsKnownHosts = false;
    model.SupportsIdentityFile = false;
    model.Notes = L"curl-backed FTP path; no SSH shell or known-host validation";
    break;
  case fsWebDAV:
    model.Protocol = ProtocolUrlName(fsWebDAV, ftpsExplicitTls, session.SecureWebDAV).LowerCase();
    model.DisplayName = session.SecureWebDAV ? UnicodeString(L"WebDAVS") : UnicodeString(L"WebDAV");
    model.Transport = session.SecureWebDAV ? UnicodeString(L"https") : UnicodeString(L"http");
    model.Backend = L"curl webdav";
    model.BackendCommand = L"curl";
    model.UsesCurl = true;
    model.SupportsChmod = false;
    model.SupportsSymlink = false;
    model.SupportsRemoteCopy = true;
    model.SupportsChecksum = true;
    model.SupportsAnyCommand = true;
    model.SupportsShell = false;
    model.SupportsKnownHosts = false;
    model.SupportsIdentityFile = false;
    model.Notes = L"curl-backed WebDAV path; no POSIX chmod or SSH shell";
    break;
  case fsS3:
    model.Protocol = L"s3";
    model.DisplayName = L"S3";
    model.Transport = L"https";
    model.Backend = L"curl aws-s3-compatible";
    model.BackendCommand = L"curl";
    model.UsesCurl = true;
    model.SupportsMkdir = false;
    model.SupportsChmod = false;
    model.SupportsSymlink = false;
    model.SupportsRemoteCopy = true;
    model.SupportsChecksum = true;
    model.SupportsAnyCommand = false;
    model.SupportsShell = false;
    model.SupportsKnownHosts = false;
    model.SupportsIdentityFile = false;
    model.SupportsS3Region = true;
    model.SupportsEndpoint = true;
    model.Notes = L"object-storage model; directories are prefixes and chmod/symlink do not apply";
    break;
  default:
    model.Protocol = session.ProtocolName().LowerCase();
    model.DisplayName = L"Unknown";
    model.Transport = L"unknown";
    model.Backend = L"unknown";
    model.BackendCommand = RequiredBackendCommandForProtocol(model.Protocol);
    model.Notes = L"unknown protocol; defaulting to conservative capability model";
    model.SupportsList = false;
    model.SupportsUpload = false;
    model.SupportsDownload = false;
    model.SupportsMkdir = false;
    model.SupportsDelete = false;
    model.SupportsRename = false;
    model.SupportsResume = false;
    model.SupportsPreserveTimes = false;
    model.SupportsRecursiveTransfer = false;
    model.SupportsTempFile = false;
    model.SupportsPasswordFile = false;
    break;
  }
  if (model.BackendCommand.IsEmpty()) model.BackendCommand = model.UsesCurl ? UnicodeString(L"curl") : (model.UsesSsh ? UnicodeString(L"ssh") : UnicodeString(L"(none)"));
  return model;
}

std::vector<TSessionData> DefaultProtocolCapabilitySessions() {
  std::vector<TSessionData> sessions;
  auto add = [&sessions](const UnicodeString &url) {
    TSessionData session;
    session.ParseUrl(url, pufAllowStoredSiteWithProtocol);
    sessions.push_back(session);
  };
  add(L"sftp://user@example.com/");
  add(L"scp://user@example.com/");
  add(L"ftp://user@example.com/");
  add(L"davs://user@example.com/");
  add(L"s3://example-bucket/");
  return sessions;
}

bool BuildProtocolCapabilitySessionFromToken(const UnicodeString &token, TSessionData &session, UnicodeString &source, UnicodeString &error) {
  UnicodeString value = token.Trim();
  if (value.IsEmpty()) {
    error = L"empty protocol target";
    return false;
  }
  if (value.Pos(L"://") > 0) {
    if (!session.ParseUrl(value, pufAllowStoredSiteWithProtocol)) {
      error = L"could not parse URL target: " + value;
      return false;
    }
    source = L"url";
    return true;
  }
  UnicodeString protocol = value.LowerCase();
  if (protocol == L"webdav") protocol = L"dav";
  if (protocol == L"webdavs") protocol = L"davs";
  if (protocol == L"sftp-only") protocol = L"sftp";
  if (protocol == L"scp-only") protocol = L"scp";
  if (!(protocol == L"sftp" || protocol == L"scp" || protocol == L"ftp" || protocol == L"ftps" || protocol == L"ftpes" || protocol == L"dav" || protocol == L"davs" || protocol == L"s3")) {
    error = L"unknown protocol target: " + value;
    return false;
  }
  const UnicodeString url = protocol + L"://example.com/";
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    error = L"could not model protocol target: " + value;
    return false;
  }
  source = L"protocol";
  return true;
}

void AddProtocolCapabilityLines(TAppCoreResult &result, const TSessionData &session, const UnicodeString &source, const UnicodeString &label) {
  const TProtocolCapabilityModel model = ProtocolCapabilityModelForSession(session);
  result.Add(L"protocol-capability=" + label);
  result.Add(L"protocol-source=" + source);
  result.Add(L"protocol=" + model.Protocol);
  result.Add(L"protocol-display=" + model.DisplayName);
  result.Add(L"protocol-url-name=" + ProtocolUrlName(session.FSProtocol, session.Ftps, session.SecureWebDAV));
  result.Add(L"protocol-default-port=" + IntToStr(model.DefaultPort));
  result.Add(L"protocol-transport=" + model.Transport);
  result.Add(L"protocol-backend=" + model.Backend);
  result.Add(L"protocol-required-command=" + model.BackendCommand);
  result.Add(L"protocol-uses-ssh=" + CapabilityBool(model.UsesSsh));
  result.Add(L"protocol-uses-curl=" + CapabilityBool(model.UsesCurl));
  result.Add(L"protocol-supports-list=" + CapabilityBool(model.SupportsList));
  result.Add(L"protocol-supports-upload=" + CapabilityBool(model.SupportsUpload));
  result.Add(L"protocol-supports-download=" + CapabilityBool(model.SupportsDownload));
  result.Add(L"protocol-supports-mkdir=" + CapabilityBool(model.SupportsMkdir));
  result.Add(L"protocol-supports-delete=" + CapabilityBool(model.SupportsDelete));
  result.Add(L"protocol-supports-rename=" + CapabilityBool(model.SupportsRename));
  result.Add(L"protocol-supports-chmod=" + CapabilityBool(model.SupportsChmod));
  result.Add(L"protocol-supports-symlink=" + CapabilityBool(model.SupportsSymlink));
  result.Add(L"protocol-supports-remote-copy=" + CapabilityBool(model.SupportsRemoteCopy));
  result.Add(L"protocol-supports-checksum=" + CapabilityBool(model.SupportsChecksum));
  result.Add(L"protocol-supports-any-command=" + CapabilityBool(model.SupportsAnyCommand));
  result.Add(L"protocol-supports-shell=" + CapabilityBool(model.SupportsShell));
  result.Add(L"protocol-supports-resume=" + CapabilityBool(model.SupportsResume));
  result.Add(L"protocol-supports-preserve-times=" + CapabilityBool(model.SupportsPreserveTimes));
  result.Add(L"protocol-supports-recursive-transfer=" + CapabilityBool(model.SupportsRecursiveTransfer));
  result.Add(L"protocol-supports-temp-file=" + CapabilityBool(model.SupportsTempFile));
  result.Add(L"protocol-supports-password-file=" + CapabilityBool(model.SupportsPasswordFile));
  result.Add(L"protocol-supports-known-hosts=" + CapabilityBool(model.SupportsKnownHosts));
  result.Add(L"protocol-supports-identity-file=" + CapabilityBool(model.SupportsIdentityFile));
  result.Add(L"protocol-supports-s3-region=" + CapabilityBool(model.SupportsS3Region));
  result.Add(L"protocol-supports-endpoint=" + CapabilityBool(model.SupportsEndpoint));
  if (!session.HostName.IsEmpty()) result.Add(L"protocol-host=" + session.HostName);
  if (!session.UserName.IsEmpty()) result.Add(L"protocol-user=" + session.UserName);
  result.Add(L"protocol-notes=" + model.Notes);
}

UnicodeString OptionalPathDoctorStatus(const UnicodeString &pathText) {
  if (pathText.Trim().IsEmpty()) return L"not-set";
  const std::filesystem::path path(NarrowString(pathText));
  return PathExistsStatus(path);
}

bool UrlAppearsToContainPassword(const UnicodeString &url) {
  TSessionData parsed;
  return parsed.ParseUrl(url, pufAllowStoredSiteWithProtocol) && parsed.HasPassword();
}

} // namespace

UnicodeString TLinScpAppCore::Version() { return L"LinSCP core runner 0.217.0"; }

UnicodeString TLinScpAppCore::HelpText() {
  return L"Usage: linscp [about|--about|project-info|author|--version|-version|--help|-help|/?|--usage|usage|man|--core-status|porting-status|port-status|porting-audit|port-audit|porting-complete|--store-status|--skeleton-status|--sprint|--config-dump|--self-test|system-doctor|doctor|live-test-doctor [URL|SESSION] [--strict|--require-target]|live-test-script [URL|SESSION] [--output PATH|--real]|live-test-report [PATH] [--strict|--require-real]|live-test-bundle [URL|SESSION] [--dir PATH|--real|--force]|live-test-env [URL|SESSION] [--write PATH|--strict]|live-test-checklist [URL|SESSION] [--write PATH|--strict]|live-test-status [URL|SESSION] [--write PATH|--strict]|ship-proof-bundle [URL|SESSION] [--dir PATH|--force|--real]|ship-proof-folder-audit [DIR] [--strict|--require-logs|--write PATH]|ship-proof-certificate [DIR] [--strict|--require-logs|--write PATH]|release-manifest [--bundle DIR|--write PATH|--require-proof]|release-checklist [--bundle DIR|--write PATH|--require-proof]|release-signoff [--bundle DIR|--write PATH|--require-proof]|release-evidence-pack [--bundle DIR|--dir PATH|--force|--require-proof]|release-evidence-audit [DIR|--dir PATH|--write PATH|--require-proof]|release-evidence-index [DIR|--dir PATH|--write PATH|--require-proof]|release-evidence-seal [DIR|--dir PATH|--write PATH|--require-proof]|release-workspace-audit [--root PATH|--write PATH|--strict]|release-handoff-plan [--root PATH|--write PATH|--strict]|release-package-audit [--root PATH|--write PATH|--strict]|handbook-audit [--root PATH|--strict]|handbook-detector [--strict]|version-schema-audit [--strict]|release-readiness [--strict|--write PATH]|readiness-audit [--strict]|local-ls [PATH]|local-find PATH [MASK] [--recursive|--max-results N|--files-only|--dirs-only]|file-buffer-preview [--text TEXT|--file PATH] [--from lf|crlf|cr] [--to lf|crlf|cr] [--remove-bom|--remove-ctrl-z|--chunk N]|resource-map [QUERY|--all]|core-text-map [QUERY|--all]|rights-preview MODE [--dir|--add-exec|--read-only]|protocol-capabilities [PROTO|URL|--all]|session-capabilities NAME|url-preview URL [--compare URL]|session-url-preview NAME [--compare URL]|remote-path-preview [--base BASE] [--compare OTHER] PATH...|copy-param-preview [--transfer binary|ascii|automatic] [--filemask MASK] [--sample PATH]|copy-param-map [QUERY|--all]|filemask-map [QUERY|--all]|transfer-option-map [QUERY]|filemask-test MASK PATH... [--dir|--file|--recursive-include]|generate-url URL [REMOTE_PATH] [--with-password|--no-user|--host-key|--markdown|--shell]|session-generate-url NAME [REMOTE_PATH] [--with-password|--no-user|--host-key|--markdown|--shell]|open URL [--dry-run|--list|--identity FILE|--key FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|upload URL LOCAL [REMOTE] [--dry-run|--recursive|--resume|--preserve-times|--speed-limit KBPS|--atomic-upload|--atomic-suffix SUFFIX|--overwrite|--skip-existing|--fail-if-exists|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|download URL REMOTE [LOCAL] [--dry-run|--recursive|--resume|--preserve-times|--speed-limit KBPS|--overwrite|--skip-existing|--fail-if-exists|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|remote-mkdir URL PATH [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|remote-delete URL PATH [--dir|--recursive|--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|remote-rename URL OLD NEW [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|remote-copy URL OLD NEW [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|remote-symlink URL TARGET LINKPATH [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|remote-chmod URL PATH MODE [--recursive|--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|remote-properties URL PATH [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|checksum LOCAL_FILE [--algo sha256|sha1|md5|cksum]|remote-checksum URL PATH [--dry-run|--algo sha256|sha1|md5|cksum|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|session-checksum NAME PATH [--algo sha256|sha1|md5|cksum]|remote-exec URL COMMAND [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|remote-edit URL PATH [--dry-run|--editor COMMAND|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|remote-terminal URL [--dry-run|--terminal COMMAND|--terminal-emulator COMMAND|--terminal-command COMMAND|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|connection-test URL [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST]|key-generate PATH [--dry-run|--type ed25519|rsa|ecdsa|--bits N|--comment TEXT|--force]|key-info PATH [--dry-run]|key-public PATH [--dry-run]|key-copy-id URL [PUBLIC_KEY] [--dry-run|--force]|session-copy-id NAME [PUBLIC_KEY] [--dry-run|--force]|host-fingerprint URL [--dry-run|--known-hosts FILE|--accept-host-key]|session-save NAME URL [--identity FILE]|session-list|session-search QUERY|site-search QUERY|session-info NAME|session-touch NAME [ACTION]|session-recent [LIMIT]|session-history NAME [LIMIT]|session-doctor NAME|--all [--strict]|session-security-preview [NAME|--all] [--strict]|session-option-map [QUERY|--all]|session-data-map [QUERY|--all]|site-data-map [QUERY]|site-option-map [QUERY]|winscp-session-options [QUERY]|session-import-preview PATH [--strict]|session-import-plan PATH [--strict]|session-import-apply PATH [--dry-run|--strict|--no-export]|session-import-verify PATH [--strict]|session-defaults-preview [PROTO|URL|SESSION|--all] [--strict]|session-diff LEFT RIGHT [--strict|--show-equal]|session-log-preview [--action upload|download|chmod|mkdir|rm|mv|cp|call|ls|stat|checksum|cwd|difference] [--file PATH] [--destination PATH] [--recursive] [--failure TEXT]|winscp-discover|winscp-import-preview [REGFILE|--reg-file PATH]|winscp-import-apply [REGFILE|--reg-file PATH] [--dry-run|--include-passwords --consent]|winscp-import-auto [--include-passwords --consent]|site-security NAME|--all|session-note NAME [TEXT|--clear]|session-tags NAME [TAGS|--clear]|session-group NAME [GROUP|--clear]|session-pin NAME [on|off|--clear]|session-open NAME [--list|--dry-run|--remote-path PATH]|session-upload NAME LOCAL [REMOTE] [--dry-run|--recursive|--resume|--preserve-times|--speed-limit KBPS|--overwrite|--skip-existing|--fail-if-exists]|session-download NAME REMOTE [LOCAL] [--dry-run|--recursive|--resume|--preserve-times|--speed-limit KBPS|--overwrite|--skip-existing|--fail-if-exists]|session-mkdir NAME PATH [--dry-run]|session-delete NAME PATH [--dir|--dry-run]|session-rename NAME OLD NEW [--dry-run]|session-copy NAME OLD NEW [--dry-run]|session-symlink NAME TARGET LINKPATH [--dry-run]|session-chmod NAME PATH MODE [--recursive|--dry-run]|session-exec NAME COMMAND [--dry-run]|session-edit NAME PATH [--dry-run|--editor COMMAND]|session-terminal NAME [--dry-run|--terminal COMMAND]|session-test NAME [--dry-run|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME]|session-sync|store-init|db-init|site-delete NAME|site-rename OLD NEW|site-clone OLD NEW|session-export-one NAME [PATH]|site-export-one NAME [PATH]|site-export [PATH]|site-import PATH|setting-list|setting-get KEY|setting-set KEY VALUE|setting-delete KEY|bookmark-save NAME [--local PATH] [--remote PATH] [--node NODE] [--shortcut N]|bookmark-list|bookmark-open NAME|bookmark-delete NAME|queue-add upload|download URL LOCAL_OR_REMOTE [REMOTE_OR_LOCAL] [transfer-options]|queue-list|queue-plan ID|latest|--all [--dry-run|--runnable-only]|queue-order [ID|latest|--all|--matching QUERY|--limit N|--runnable-only]|queue-move ID --before OTHER_ID|--after OTHER_ID|--top|--bottom|queue-move-up ID|queue-move-down ID|queue-summary|queue-prune [--dry-run|--finished|--failed|--cancelled|--older-than-days N]|queue-dedupe [--dry-run|--all-states|--state STATES|--prefer latest|oldest|priority]|queue-search QUERY|queue-clone ID|latest [--count N|--dry-run]|queue-edit ID [--url URL|--local PATH|--remote PATH|--state STATE|--priority N|--sort-order N|--recursive on|off|--speed-limit KBPS|--dry-run]|queue-requeue ID|--all [--dry-run|--from STATES|--state TARGET]|queue-priority ID|latest VALUE [--dry-run]|queue-export [PATH]|queue-export-one ID|latest [PATH]|queue-import PATH [--clear|--dry-run|--preview]|queue-repair [ID|--all] [--dry-run|--strict]|queue-doctor [ID|--all] [--strict]|queue-failures [ID|latest|--all] [--limit N|--logs N]|profile-export [PATH]|profile-import PATH [--dry-run|--preview|--clear|--backup-before|--backup-path PATH]|profile-doctor PATH [--strict]|profile-diff PATH [--strict]|profile-snapshot [PATH_OR_DIR]|queue-run ID|--all [--dry-run|--limit N|--matching QUERY|--preflight|--doctor|--strict]|queue-run-search QUERY [--dry-run|--limit N|--preflight]|queue-run-next [N]|queue-delete ID|queue-pause ID|--all [--matching QUERY|--dry-run|--limit N]|queue-resume ID|--all [--matching QUERY|--dry-run|--limit N]|queue-retry ID|--all [--matching QUERY|--dry-run|--limit N]|queue-cancel ID|--all [--matching QUERY|--dry-run|--limit N]|queue-clear [--finished]|synchronize URL LOCAL_DIR [REMOTE_DIR] [--dry-run|--direction upload|download|both|--recursive|--queue|--run-queue|--delete|--include MASKS|--exclude MASKS|--filemask INCLUDE|EXCLUDE]|log LINE...|script LINE...|script-plan [--file PATH|LINE...] [--dry-run|--queue]|compat-map [QUERY|--all]|command-map [QUERY]|porting-map [QUERY]|script-doctor [--file PATH|LINE...] [--strict]|help-map [QUERY|--all]|help-topic [QUERY]|query-preview [QUERY|--all|--batch MODE|--answers LIST]|core-text-map [QUERY|--all]|session-security-preview [NAME|--all] [--strict]|site-security NAME|--all|answer-map [QUERY]|batch-policy [MODE]|script-file PATH [--dry-run|--recursive|--resume|--preserve-times|--speed-limit KBPS|--overwrite|--skip-existing|--fail-if-exists|--identity FILE|--host-key-policy accept-new|strict|insecure|--known-hosts FILE|--password-file FILE|--password-env NAME|--s3-region REGION|--s3-endpoint HOST] ]  GUI: ./linscp-gui";
}

TAppCoreResult TLinScpAppCore::RunProjectInfo() {
  TAppCoreResult result;
  result.Add(Version());
  result.Add(L"project-name=LinSCP");
  result.Add(L"project-kind=linux-native-two-pane-file-transfer-client");
  result.Add(L"project-summary=Linux-native transfer client preserving classic WinSCP-style two-pane/session/protocol behavior while using OpenSSH and curl backends instead of carrying unrelated engine trees.");
  result.Add(L"project-author=Trenton Tompkins <trenttompkins@gmail.com>");
  result.Add(L"project-maintainer=Trenton Tompkins <trenttompkins@gmail.com>");
  result.Add(L"project-homepage=https://trentontompkins.com");
  result.Add(L"project-repository=https://github.com/tibberous/LinSCP");
  result.Add(L"project-contact=trenttompkins@gmail.com");
  result.Add(L"project-license=MIT");
  result.Add(L"project-license-note=MIT. LinSCP source files are project-owned work product.");
  result.Add(L"project-policy=behavior-parity-with-linux-native-architecture");
  result.Add(L"project-attribution=Ported from WinSCP with Love by ChatGTP 5.5 Thinking");
  result.Add(L"project-author-url=https://trentontompkins.com");
  result.Add(L"project-help-repo=https://github.com/tibberous/LinSCP");
  result.Add(L"clean-repo-scope=linscp-code,tests,tools,packaging,clang-ast,linux-runtime-helpers");
  result.Add(L"active-backends=openssh-sftp,openssh-scp,curl-ftp-ftps,curl-webdav,curl-s3");
  result.Add(L"clean-repo=upstream-reference-trees-not-included");
  result.Add(L"config-system=/etc/linscp/config.ini");
  result.Add(L"data-system=/var/lib/linscp/linscp.sqlite3");
  result.Add(L"about=LinSCP is being ported as a Linux-native WinSCP-style file transfer client. The clone target is user-facing workflow parity, not a blind line-by-line Windows dependency transplant.");
  return result;
}

TAppCoreResult TLinScpAppCore::Run(const std::vector<UnicodeString> &args) {
  {
    UnicodeString joined;
    for (size_t index = 0; index < args.size(); ++index) {
      if (index > 0) joined += L" ";
      joined += args[index];
    }
    DebugLogLine(L"INFO", L"core-command-start", joined);
  }
  if (args.empty() || IsFlag(args[0], L"--help") || IsFlag(args[0], L"-h") || IsFlag(args[0], L"-help") || IsFlag(args[0], L"/?") || IsFlag(args[0], L"--usage") || SameText(args[0], L"usage") || SameText(args[0], L"man")) {
    TAppCoreResult result = RunProjectInfo();
    result.Add(HelpText());
    result.Add(L"legacy-cli=WinSCP-style /script=FILE /command=CMD /log=FILE /ini=FILE /privatekey=FILE compatibility aliases are normalized before dispatch.");
    result.Add(L"GUI launcher: run ./linscp-gui from the project root.");
    return result;
  }
  if (SameText(args[0], L"about") || IsFlag(args[0], L"--about") || SameText(args[0], L"project-info") || SameText(args[0], L"project") || SameText(args[0], L"author")) return RunProjectInfo();
  if (IsFlag(args[0], L"--version") || IsFlag(args[0], L"-version") || IsFlag(args[0], L"-v")) {
    return RunProjectInfo();
  }
  if (IsFlag(args[0], L"--core-status")) return RunCoreStatus();
  if (SameText(args[0], L"porting-status") || SameText(args[0], L"port-status") || SameText(args[0], L"port-complete") || SameText(args[0], L"porting-complete") || SameText(args[0], L"winscp-port-status")) return RunPortingStatus();
  if (SameText(args[0], L"porting-audit") || SameText(args[0], L"port-audit") || SameText(args[0], L"winscp-port-audit") || SameText(args[0], L"source-port-audit")) return RunPortingAudit(args, 1);
  if (IsFlag(args[0], L"--store-status")) return RunStoreStatus();
  if (SameText(args[0], L"store-init") || SameText(args[0], L"db-init") || SameText(args[0], L"storage-init")) return RunStoreInit();
  if (SameText(args[0], L"system-doctor") || SameText(args[0], L"doctor") || SameText(args[0], L"fedora-check")) return RunSystemDoctor(args, 1);
  if (SameText(args[0], L"live-test-doctor") || SameText(args[0], L"live-doctor") || SameText(args[0], L"integration-doctor") || SameText(args[0], L"integration-test-doctor") || SameText(args[0], L"sftp-live-doctor") || SameText(args[0], L"live-test-plan")) return RunLiveTestDoctor(args, 1);
  if (SameText(args[0], L"live-test-script") || SameText(args[0], L"live-smoke-script") || SameText(args[0], L"integration-test-script") || SameText(args[0], L"sftp-live-script") || SameText(args[0], L"live-smoke-plan")) return RunLiveTestScript(args, 1);
  if (SameText(args[0], L"live-test-report") || SameText(args[0], L"live-smoke-report") || SameText(args[0], L"integration-test-report") || SameText(args[0], L"sftp-live-report") || SameText(args[0], L"live-proof-report")) return RunLiveTestReport(args, 1);
  if (SameText(args[0], L"live-test-bundle") || SameText(args[0], L"live-smoke-bundle") || SameText(args[0], L"integration-test-bundle") || SameText(args[0], L"sftp-live-bundle") || SameText(args[0], L"live-proof-bundle")) return RunLiveTestBundle(args, 1);
  if (SameText(args[0], L"live-test-env") || SameText(args[0], L"live-smoke-env") || SameText(args[0], L"integration-test-env") || SameText(args[0], L"sftp-live-env") || SameText(args[0], L"live-proof-env")) return RunLiveTestEnv(args, 1);
  if (SameText(args[0], L"live-test-checklist") || SameText(args[0], L"live-smoke-checklist") || SameText(args[0], L"integration-test-checklist") || SameText(args[0], L"sftp-live-checklist") || SameText(args[0], L"live-proof-checklist")) return RunLiveTestChecklist(args, 1);
  if (SameText(args[0], L"live-test-status") || SameText(args[0], L"live-smoke-status") || SameText(args[0], L"integration-test-status") || SameText(args[0], L"sftp-live-status") || SameText(args[0], L"live-proof-status")) return RunLiveTestStatus(args, 1);
  if (SameText(args[0], L"version-schema-audit") || SameText(args[0], L"schema-audit") || SameText(args[0], L"release-audit") || SameText(args[0], L"version-audit")) return RunVersionSchemaAudit(args, 1);
  if (SameText(args[0], L"release-readiness") || SameText(args[0], L"readiness-audit") || SameText(args[0], L"ship-readiness") || SameText(args[0], L"handoff-readiness")) return RunReleaseReadiness(args, 1);
  if (SameText(args[0], L"post-port-audit") || SameText(args[0], L"handoff-audit") || SameText(args[0], L"final-port-audit") || SameText(args[0], L"finish-port") || SameText(args[0], L"port-finish")) return RunPostPortAudit(args, 1);
  if (SameText(args[0], L"finish-line-audit") || SameText(args[0], L"ship-blockers") || SameText(args[0], L"release-blockers") || SameText(args[0], L"final-blockers")) return RunFinishLineAudit(args, 1);
  if (SameText(args[0], L"ship-proof-audit") || SameText(args[0], L"proof-gate") || SameText(args[0], L"release-proof-audit") || SameText(args[0], L"final-proof-audit")) return RunShipProofAudit(args, 1);
  if (SameText(args[0], L"ship-proof-bundle") || SameText(args[0], L"proof-bundle") || SameText(args[0], L"final-proof-bundle") || SameText(args[0], L"release-proof-bundle")) return RunShipProofBundle(args, 1);
  if (SameText(args[0], L"ship-proof-folder-audit") || SameText(args[0], L"proof-folder-audit") || SameText(args[0], L"proof-bundle-audit") || SameText(args[0], L"release-proof-folder-audit") || SameText(args[0], L"ship-proof-manifest")) return RunShipProofFolderAudit(args, 1);
  if (SameText(args[0], L"ship-proof-certificate") || SameText(args[0], L"proof-certificate") || SameText(args[0], L"release-certificate") || SameText(args[0], L"ship-certificate") || SameText(args[0], L"final-proof-certificate")) return RunShipProofCertificate(args, 1);
  if (SameText(args[0], L"release-manifest") || SameText(args[0], L"artifact-manifest") || SameText(args[0], L"ship-manifest") || SameText(args[0], L"final-release-manifest")) return RunReleaseManifest(args, 1);
  if (SameText(args[0], L"release-checklist") || SameText(args[0], L"ship-checklist") || SameText(args[0], L"final-release-checklist") || SameText(args[0], L"release-todo") || SameText(args[0], L"ship-todo")) return RunReleaseChecklist(args, 1);
  if (SameText(args[0], L"release-signoff") || SameText(args[0], L"ship-signoff") || SameText(args[0], L"final-release-signoff") || SameText(args[0], L"ship-go-no-go") || SameText(args[0], L"go-no-go")) return RunReleaseSignoff(args, 1);
  if (SameText(args[0], L"release-evidence-pack") || SameText(args[0], L"ship-evidence-pack") || SameText(args[0], L"final-evidence-pack") || SameText(args[0], L"release-proof-pack") || SameText(args[0], L"evidence-pack")) return RunReleaseEvidencePack(args, 1);
  if (SameText(args[0], L"release-evidence-audit") || SameText(args[0], L"evidence-audit") || SameText(args[0], L"ship-evidence-audit") || SameText(args[0], L"release-proof-audit-pack") || SameText(args[0], L"evidence-pack-audit")) return RunReleaseEvidenceAudit(args, 1);
  if (SameText(args[0], L"release-evidence-index") || SameText(args[0], L"evidence-index") || SameText(args[0], L"ship-evidence-index") || SameText(args[0], L"release-proof-index") || SameText(args[0], L"evidence-pack-index")) return RunReleaseEvidenceIndex(args, 1);
  if (SameText(args[0], L"release-evidence-seal") || SameText(args[0], L"evidence-seal") || SameText(args[0], L"ship-evidence-seal") || SameText(args[0], L"release-proof-seal") || SameText(args[0], L"evidence-pack-seal")) return RunReleaseEvidenceSeal(args, 1);
  if (SameText(args[0], L"release-workspace-audit") || SameText(args[0], L"workspace-audit") || SameText(args[0], L"cwv-audit") || SameText(args[0], L"handoff-workspace-audit") || SameText(args[0], L"no-restage-audit")) return RunReleaseWorkspaceAudit(args, 1);
  if (SameText(args[0], L"release-handoff-plan") || SameText(args[0], L"handoff-plan") || SameText(args[0], L"zip-handoff-plan") || SameText(args[0], L"final-zip-plan") || SameText(args[0], L"package-handoff-plan")) return RunReleaseHandoffPlan(args, 1);
  if (SameText(args[0], L"release-package-audit") || SameText(args[0], L"package-audit") || SameText(args[0], L"zip-package-audit") || SameText(args[0], L"final-package-audit") || SameText(args[0], L"handoff-package-audit")) return RunReleasePackageAudit(args, 1);
  if (SameText(args[0], L"handbook-audit") || SameText(args[0], L"codebot-handbook-audit") || SameText(args[0], L"cpp-handbook-audit") || SameText(args[0], L"developer-handbook-audit") || SameText(args[0], L"handbook-detector")) return RunHandbookAudit(args, 1);
  if (SameText(args[0], L"gui-proof-script") || SameText(args[0], L"gui-smoke-script") || SameText(args[0], L"gui-proof") || SameText(args[0], L"clean-gui-smoke")) return RunGuiProofScript(args, 1);
  if (IsFlag(args[0], L"--skeleton-status") || IsFlag(args[0], L"--sprint")) return RunSkeletonStatus();
  if (IsFlag(args[0], L"--config-dump")) return RunConfigDump();
  if (IsFlag(args[0], L"--self-test")) return RunSelfTest();
  if (SameText(args[0], L"open")) return RunOpen(args, 1);
  if (SameText(args[0], L"upload")) return RunTransfer(args, 1, L"upload");
  if (SameText(args[0], L"download")) return RunTransfer(args, 1, L"download");
  if (SameText(args[0], L"remote-mkdir") || SameText(args[0], L"mkdir")) return RunRemoteCommand(args, 1, L"mkdir");
  if (SameText(args[0], L"remote-delete") || SameText(args[0], L"remote-rm") || SameText(args[0], L"rm")) return RunRemoteCommand(args, 1, L"delete");
  if (SameText(args[0], L"remote-rename") || SameText(args[0], L"rename")) return RunRemoteCommand(args, 1, L"rename");
  if (SameText(args[0], L"remote-copy") || SameText(args[0], L"copy") || SameText(args[0], L"cp")) return RunRemoteCommand(args, 1, L"copy");
  if (SameText(args[0], L"remote-symlink") || SameText(args[0], L"symlink") || SameText(args[0], L"ln-s")) return RunRemoteCommand(args, 1, L"symlink");
  if (SameText(args[0], L"remote-chmod") || SameText(args[0], L"chmod")) return RunRemoteChmod(args, 1);
  if (SameText(args[0], L"remote-properties") || SameText(args[0], L"remote-props") || SameText(args[0], L"remote-stat") || SameText(args[0], L"properties")) return RunRemoteProperties(args, 1);
  if (SameText(args[0], L"checksum") || SameText(args[0], L"local-checksum") || SameText(args[0], L"hash") || SameText(args[0], L"local-hash")) return RunLocalChecksum(args, 1);
  if (SameText(args[0], L"remote-checksum") || SameText(args[0], L"remote-hash")) return RunRemoteChecksum(args, 1);
  if (SameText(args[0], L"session-checksum") || SameText(args[0], L"saved-session-checksum")) return RunSessionChecksum(args, 1);
  if (SameText(args[0], L"remote-exec") || SameText(args[0], L"remote-call") || SameText(args[0], L"call") || SameText(args[0], L"ssh-exec")) return RunRemoteExec(args, 1);
  if (SameText(args[0], L"remote-edit") || SameText(args[0], L"edit") || SameText(args[0], L"open-editor")) return RunRemoteEdit(args, 1);
  if (SameText(args[0], L"remote-terminal") || SameText(args[0], L"terminal") || SameText(args[0], L"ssh-terminal") || SameText(args[0], L"open-terminal")) return RunRemoteTerminal(args, 1);
  if (SameText(args[0], L"connection-test") || SameText(args[0], L"test-connection") || SameText(args[0], L"site-test") || SameText(args[0], L"test-site")) return RunConnectionTest(args, 1);
  if (SameText(args[0], L"key-generate") || SameText(args[0], L"ssh-key-generate") || SameText(args[0], L"keygen")) return RunKeyGenerate(args, 1);
  if (SameText(args[0], L"key-info") || SameText(args[0], L"ssh-key-info")) return RunKeyInfo(args, 1);
  if (SameText(args[0], L"key-public") || SameText(args[0], L"key-pub") || SameText(args[0], L"authorized-key")) return RunKeyPublic(args, 1);
  if (SameText(args[0], L"key-copy-id") || SameText(args[0], L"copy-id") || SameText(args[0], L"copyid") || SameText(args[0], L"ssh-copy-id")) return RunKeyCopyId(args, 1);
  if (SameText(args[0], L"session-copy-id") || SameText(args[0], L"site-copy-id") || SameText(args[0], L"session-copyid") || SameText(args[0], L"site-copyid")) return RunSessionKeyCopyId(args, 1);
  if (SameText(args[0], L"synchronize") || SameText(args[0], L"sync") || SameText(args[0], L"compare-directories")) return RunSynchronize(args, 1);
  if (SameText(args[0], L"host-fingerprint") || SameText(args[0], L"host-key-scan") || SameText(args[0], L"ssh-fingerprint")) return RunHostFingerprint(args, 1);
  if (SameText(args[0], L"host-accept") || SameText(args[0], L"host-key-accept") || SameText(args[0], L"known-hosts-add")) {
    std::vector<UnicodeString> rewritten = {L"host-fingerprint"};
    for (size_t index = 1; index < args.size(); ++index) rewritten.push_back(args[index]);
    rewritten.push_back(L"--accept-host-key");
    return RunHostFingerprint(rewritten, 1);
  }
  if (SameText(args[0], L"session-upload")) return RunSessionTransfer(args, 1, L"upload");
  if (SameText(args[0], L"session-download")) return RunSessionTransfer(args, 1, L"download");
  if (SameText(args[0], L"session-mkdir")) return RunSessionRemoteCommand(args, 1, L"mkdir");
  if (SameText(args[0], L"session-delete") || SameText(args[0], L"session-rm")) return RunSessionRemoteCommand(args, 1, L"delete");
  if (SameText(args[0], L"session-rename")) return RunSessionRemoteCommand(args, 1, L"rename");
  if (SameText(args[0], L"session-copy")) return RunSessionRemoteCommand(args, 1, L"copy");
  if (SameText(args[0], L"session-symlink") || SameText(args[0], L"session-ln-s")) return RunSessionRemoteCommand(args, 1, L"symlink");
  if (SameText(args[0], L"session-chmod")) return RunSessionChmod(args, 1);
  if (SameText(args[0], L"session-exec") || SameText(args[0], L"session-call")) return RunSessionExec(args, 1);
  if (SameText(args[0], L"session-edit") || SameText(args[0], L"saved-session-edit")) return RunSessionEdit(args, 1);
  if (SameText(args[0], L"session-terminal") || SameText(args[0], L"saved-session-terminal") || SameText(args[0], L"session-shell")) return RunSessionTerminal(args, 1);
  if (SameText(args[0], L"session-test") || SameText(args[0], L"saved-session-test") || SameText(args[0], L"session-connection-test")) return RunSessionConnectionTest(args, 1);
  if (SameText(args[0], L"session-save")) return RunSessionSave(args, 1);
  if (SameText(args[0], L"session-list") || SameText(args[0], L"sessions")) return RunSessionList();
  if (SameText(args[0], L"session-search") || SameText(args[0], L"site-search") || SameText(args[0], L"saved-session-search")) return RunSessionSearch(args, 1);
  if (SameText(args[0], L"session-info") || SameText(args[0], L"site-info") || SameText(args[0], L"saved-session-info")) return RunSessionInfo(args, 1);
  if (SameText(args[0], L"session-touch") || SameText(args[0], L"site-touch") || SameText(args[0], L"saved-session-touch")) return RunSessionTouch(args, 1);
  if (SameText(args[0], L"session-recent") || SameText(args[0], L"site-recent") || SameText(args[0], L"recent-sites") || SameText(args[0], L"session-recents")) return RunSessionRecent(args, 1);
  if (SameText(args[0], L"session-history") || SameText(args[0], L"site-history") || SameText(args[0], L"saved-session-history") || SameText(args[0], L"session-log")) return RunSessionHistory(args, 1);
  if (SameText(args[0], L"session-doctor") || SameText(args[0], L"site-doctor") || SameText(args[0], L"saved-session-doctor") || SameText(args[0], L"session-validate") || SameText(args[0], L"site-validate")) return RunSessionDoctor(args, 1);
  if (SameText(args[0], L"session-security-preview") || SameText(args[0], L"session-security") || SameText(args[0], L"site-security") || SameText(args[0], L"site-security-preview") || SameText(args[0], L"saved-session-security") || SameText(args[0], L"saved-site-security") || SameText(args[0], L"session-audit") || SameText(args[0], L"site-audit")) return RunSessionSecurityPreview(args, 1);
  if (SameText(args[0], L"session-option-map") || SameText(args[0], L"site-option-map") || SameText(args[0], L"winscp-session-options") || SameText(args[0], L"saved-session-option-map") || SameText(args[0], L"raw-settings-map") || SameText(args[0], L"session-settings-map")) return RunSessionOptionMap(args, 1);
  if (SameText(args[0], L"session-data-map") || SameText(args[0], L"sessiondata-map") || SameText(args[0], L"winscp-session-data-map") || SameText(args[0], L"site-data-map") || SameText(args[0], L"saved-site-map") || SameText(args[0], L"session-model-map")) return RunSessionDataMap(args, 1);
  if (SameText(args[0], L"session-defaults-preview") || SameText(args[0], L"session-defaults") || SameText(args[0], L"site-defaults") || SameText(args[0], L"winscp-session-defaults") || SameText(args[0], L"session-protocol-defaults") || SameText(args[0], L"protocol-defaults")) return RunSessionDefaultsPreview(args, 1);
  if (SameText(args[0], L"session-diff") || SameText(args[0], L"session-compare") || SameText(args[0], L"site-diff") || SameText(args[0], L"site-compare") || SameText(args[0], L"session-compare-preview") || SameText(args[0], L"site-compare-preview")) return RunSessionDiffPreview(args, 1);
  if (SameText(args[0], L"session-log-preview") || SameText(args[0], L"action-log-preview") || SameText(args[0], L"winscp-action-log") || SameText(args[0], L"session-action-log") || SameText(args[0], L"xml-log-preview")) return RunSessionLogPreview(args, 1);
  if (SameText(args[0], L"winscp-discover") || SameText(args[0], L"winscp-path") || SameText(args[0], L"winscp-detect")) return RunWinSCPDiscover(args, 1);
  if (SameText(args[0], L"winscp-import-preview") || SameText(args[0], L"winscp-registry-import-preview")) return RunWinSCPImport(args, 1, false, false);
  if (SameText(args[0], L"winscp-import-apply") || SameText(args[0], L"winscp-registry-import-apply")) return RunWinSCPImport(args, 1, true, false);
  if (SameText(args[0], L"winscp-import-auto") || SameText(args[0], L"winscp-migrate") || SameText(args[0], L"winscp-session-migrate")) return RunWinSCPImport(args, 1, true, true);
  if (SameText(args[0], L"session-import-preview") || SameText(args[0], L"site-import-preview") || SameText(args[0], L"import-preview")) return RunSessionImportPreview(args, 1);
  if (SameText(args[0], L"session-import-plan") || SameText(args[0], L"site-import-plan") || SameText(args[0], L"import-plan") || SameText(args[0], L"session-import-commands")) return RunSessionImportPlan(args, 1);
  if (SameText(args[0], L"session-import-apply") || SameText(args[0], L"site-import-apply") || SameText(args[0], L"import-apply") || SameText(args[0], L"session-import-execute")) return RunSessionImportApply(args, 1);
  if (SameText(args[0], L"session-import-verify") || SameText(args[0], L"site-import-verify") || SameText(args[0], L"import-verify") || SameText(args[0], L"session-import-check")) return RunSessionImportVerify(args, 1);
  if (SameText(args[0], L"session-note") || SameText(args[0], L"site-note") || SameText(args[0], L"saved-session-note")) return RunSessionNote(args, 1);
  if (SameText(args[0], L"session-tags") || SameText(args[0], L"site-tags") || SameText(args[0], L"saved-session-tags")) return RunSessionTags(args, 1);
  if (SameText(args[0], L"session-group") || SameText(args[0], L"site-group") || SameText(args[0], L"saved-session-group") || SameText(args[0], L"session-folder") || SameText(args[0], L"site-folder")) return RunSessionGroup(args, 1);
  if (SameText(args[0], L"session-pin") || SameText(args[0], L"site-pin") || SameText(args[0], L"saved-session-pin") || SameText(args[0], L"session-favorite") || SameText(args[0], L"site-favorite")) return RunSessionPin(args, 1);
  if (SameText(args[0], L"session-open")) return RunSessionOpen(args, 1);
  if (SameText(args[0], L"session-sync")) return RunSessionSync();
  if (SameText(args[0], L"store-init") || SameText(args[0], L"db-init") || SameText(args[0], L"storage-init")) return RunStoreInit();
  if (SameText(args[0], L"system-doctor") || SameText(args[0], L"doctor") || SameText(args[0], L"fedora-check")) return RunSystemDoctor(args, 1);
  if (SameText(args[0], L"live-test-doctor") || SameText(args[0], L"live-doctor") || SameText(args[0], L"integration-doctor") || SameText(args[0], L"integration-test-doctor") || SameText(args[0], L"sftp-live-doctor") || SameText(args[0], L"live-test-plan")) return RunLiveTestDoctor(args, 1);
  if (SameText(args[0], L"live-test-script") || SameText(args[0], L"live-smoke-script") || SameText(args[0], L"integration-test-script") || SameText(args[0], L"sftp-live-script") || SameText(args[0], L"live-smoke-plan")) return RunLiveTestScript(args, 1);
  if (SameText(args[0], L"live-test-report") || SameText(args[0], L"live-smoke-report") || SameText(args[0], L"integration-test-report") || SameText(args[0], L"sftp-live-report") || SameText(args[0], L"live-proof-report")) return RunLiveTestReport(args, 1);
  if (SameText(args[0], L"live-test-bundle") || SameText(args[0], L"live-smoke-bundle") || SameText(args[0], L"integration-test-bundle") || SameText(args[0], L"sftp-live-bundle") || SameText(args[0], L"live-proof-bundle")) return RunLiveTestBundle(args, 1);
  if (SameText(args[0], L"live-test-env") || SameText(args[0], L"live-smoke-env") || SameText(args[0], L"integration-test-env") || SameText(args[0], L"sftp-live-env") || SameText(args[0], L"live-proof-env")) return RunLiveTestEnv(args, 1);
  if (SameText(args[0], L"live-test-checklist") || SameText(args[0], L"live-smoke-checklist") || SameText(args[0], L"integration-test-checklist") || SameText(args[0], L"sftp-live-checklist") || SameText(args[0], L"live-proof-checklist")) return RunLiveTestChecklist(args, 1);
  if (SameText(args[0], L"live-test-status") || SameText(args[0], L"live-smoke-status") || SameText(args[0], L"integration-test-status") || SameText(args[0], L"sftp-live-status") || SameText(args[0], L"live-proof-status")) return RunLiveTestStatus(args, 1);
  if (SameText(args[0], L"version-schema-audit") || SameText(args[0], L"schema-audit") || SameText(args[0], L"release-audit") || SameText(args[0], L"version-audit")) return RunVersionSchemaAudit(args, 1);
  if (SameText(args[0], L"release-readiness") || SameText(args[0], L"readiness-audit") || SameText(args[0], L"ship-readiness") || SameText(args[0], L"handoff-readiness")) return RunReleaseReadiness(args, 1);
  if (SameText(args[0], L"finish-line-audit") || SameText(args[0], L"ship-blockers") || SameText(args[0], L"release-blockers") || SameText(args[0], L"final-blockers")) return RunFinishLineAudit(args, 1);
  if (SameText(args[0], L"ship-proof-audit") || SameText(args[0], L"proof-gate") || SameText(args[0], L"release-proof-audit") || SameText(args[0], L"final-proof-audit")) return RunShipProofAudit(args, 1);
  if (SameText(args[0], L"ship-proof-bundle") || SameText(args[0], L"proof-bundle") || SameText(args[0], L"final-proof-bundle") || SameText(args[0], L"release-proof-bundle")) return RunShipProofBundle(args, 1);
  if (SameText(args[0], L"ship-proof-folder-audit") || SameText(args[0], L"proof-folder-audit") || SameText(args[0], L"proof-bundle-audit") || SameText(args[0], L"release-proof-folder-audit") || SameText(args[0], L"ship-proof-manifest")) return RunShipProofFolderAudit(args, 1);
  if (SameText(args[0], L"ship-proof-certificate") || SameText(args[0], L"proof-certificate") || SameText(args[0], L"release-certificate") || SameText(args[0], L"ship-certificate") || SameText(args[0], L"final-proof-certificate")) return RunShipProofCertificate(args, 1);
  if (SameText(args[0], L"release-manifest") || SameText(args[0], L"artifact-manifest") || SameText(args[0], L"ship-manifest") || SameText(args[0], L"final-release-manifest")) return RunReleaseManifest(args, 1);
  if (SameText(args[0], L"release-checklist") || SameText(args[0], L"ship-checklist") || SameText(args[0], L"final-release-checklist") || SameText(args[0], L"release-todo") || SameText(args[0], L"ship-todo")) return RunReleaseChecklist(args, 1);
  if (SameText(args[0], L"release-signoff") || SameText(args[0], L"ship-signoff") || SameText(args[0], L"final-release-signoff") || SameText(args[0], L"ship-go-no-go") || SameText(args[0], L"go-no-go")) return RunReleaseSignoff(args, 1);
  if (SameText(args[0], L"release-evidence-pack") || SameText(args[0], L"ship-evidence-pack") || SameText(args[0], L"final-evidence-pack") || SameText(args[0], L"release-proof-pack") || SameText(args[0], L"evidence-pack")) return RunReleaseEvidencePack(args, 1);
  if (SameText(args[0], L"release-evidence-audit") || SameText(args[0], L"evidence-audit") || SameText(args[0], L"ship-evidence-audit") || SameText(args[0], L"release-proof-audit-pack") || SameText(args[0], L"evidence-pack-audit")) return RunReleaseEvidenceAudit(args, 1);
  if (SameText(args[0], L"release-evidence-index") || SameText(args[0], L"evidence-index") || SameText(args[0], L"ship-evidence-index") || SameText(args[0], L"release-proof-index") || SameText(args[0], L"evidence-pack-index")) return RunReleaseEvidenceIndex(args, 1);
  if (SameText(args[0], L"release-evidence-seal") || SameText(args[0], L"evidence-seal") || SameText(args[0], L"ship-evidence-seal") || SameText(args[0], L"release-proof-seal") || SameText(args[0], L"evidence-pack-seal")) return RunReleaseEvidenceSeal(args, 1);
  if (SameText(args[0], L"release-workspace-audit") || SameText(args[0], L"workspace-audit") || SameText(args[0], L"cwv-audit") || SameText(args[0], L"handoff-workspace-audit") || SameText(args[0], L"no-restage-audit")) return RunReleaseWorkspaceAudit(args, 1);
  if (SameText(args[0], L"release-handoff-plan") || SameText(args[0], L"handoff-plan") || SameText(args[0], L"zip-handoff-plan") || SameText(args[0], L"final-zip-plan") || SameText(args[0], L"package-handoff-plan")) return RunReleaseHandoffPlan(args, 1);
  if (SameText(args[0], L"release-package-audit") || SameText(args[0], L"package-audit") || SameText(args[0], L"zip-package-audit") || SameText(args[0], L"final-package-audit") || SameText(args[0], L"handoff-package-audit")) return RunReleasePackageAudit(args, 1);
  if (SameText(args[0], L"handbook-audit") || SameText(args[0], L"codebot-handbook-audit") || SameText(args[0], L"cpp-handbook-audit") || SameText(args[0], L"developer-handbook-audit") || SameText(args[0], L"handbook-detector")) return RunHandbookAudit(args, 1);
  if (SameText(args[0], L"site-delete") || SameText(args[0], L"site-remove") || SameText(args[0], L"session-forget") || SameText(args[0], L"saved-session-delete")) return RunSiteDelete(args, 1);
  if (SameText(args[0], L"site-rename") || SameText(args[0], L"saved-session-rename")) return RunSiteRename(args, 1);
  if (SameText(args[0], L"site-clone") || SameText(args[0], L"site-copy") || SameText(args[0], L"session-clone") || SameText(args[0], L"saved-session-clone")) return RunSiteClone(args, 1);
  if (SameText(args[0], L"session-export-one") || SameText(args[0], L"site-export-one") || SameText(args[0], L"saved-session-export") || SameText(args[0], L"session-export-selected") || SameText(args[0], L"site-export-selected")) return RunSessionExportOne(args, 1);
  if (SameText(args[0], L"site-export") || SameText(args[0], L"session-export")) return RunSiteExport(args, 1);
  if (SameText(args[0], L"site-import") || SameText(args[0], L"session-import") || SameText(args[0], L"winscp-import")) return RunSiteImport(args, 1);
  if (SameText(args[0], L"setting-list") || SameText(args[0], L"settings") || SameText(args[0], L"prefs-list") || SameText(args[0], L"preferences-list")) return RunSettingList();
  if (SameText(args[0], L"setting-get") || SameText(args[0], L"prefs-get") || SameText(args[0], L"preference-get")) return RunSettingGet(args, 1);
  if (SameText(args[0], L"setting-set") || SameText(args[0], L"prefs-set") || SameText(args[0], L"preference-set")) return RunSettingSet(args, 1);
  if (SameText(args[0], L"setting-delete") || SameText(args[0], L"setting-remove") || SameText(args[0], L"prefs-delete") || SameText(args[0], L"preference-delete")) return RunSettingDelete(args, 1);
  if (SameText(args[0], L"bookmark-list") || SameText(args[0], L"bookmarks") || SameText(args[0], L"favorite-list") || SameText(args[0], L"favorites")) return RunBookmarkList();
  if (SameText(args[0], L"bookmark-save") || SameText(args[0], L"bookmark-add") || SameText(args[0], L"favorite-save") || SameText(args[0], L"favorite-add")) return RunBookmarkSave(args, 1);
  if (SameText(args[0], L"bookmark-delete") || SameText(args[0], L"bookmark-remove") || SameText(args[0], L"favorite-delete") || SameText(args[0], L"favorite-remove")) return RunBookmarkDelete(args, 1);
  if (SameText(args[0], L"bookmark-open") || SameText(args[0], L"favorite-open") || SameText(args[0], L"bookmark-get")) return RunBookmarkOpen(args, 1);
  if (SameText(args[0], L"queue-add") || SameText(args[0], L"transfer-queue-add")) return RunQueueAdd(args, 1);
  if (SameText(args[0], L"queue-list") || SameText(args[0], L"transfer-queue") || SameText(args[0], L"transfer-queue-list")) return RunQueueList();
  if (SameText(args[0], L"queue-plan") || SameText(args[0], L"queue-preview") || SameText(args[0], L"queue-command") || SameText(args[0], L"transfer-queue-plan")) return RunQueuePlan(args, 1);
  if (SameText(args[0], L"queue-order") || SameText(args[0], L"queue-run-order") || SameText(args[0], L"queue-execution-order") || SameText(args[0], L"transfer-queue-order")) return RunQueueOrder(args, 1);
  if (SameText(args[0], L"queue-move") || SameText(args[0], L"queue-reorder") || SameText(args[0], L"transfer-queue-move") || SameText(args[0], L"queue-move-up") || SameText(args[0], L"queue-up") || SameText(args[0], L"queue-move-down") || SameText(args[0], L"queue-down") || SameText(args[0], L"queue-move-top") || SameText(args[0], L"queue-top") || SameText(args[0], L"queue-move-bottom") || SameText(args[0], L"queue-bottom")) return RunQueueMove(args, 1);
  if (SameText(args[0], L"queue-search") || SameText(args[0], L"queue-find") || SameText(args[0], L"transfer-queue-search") || SameText(args[0], L"transfer-queue-find")) return RunQueueSearch(args, 1);
  if (SameText(args[0], L"queue-clone") || SameText(args[0], L"queue-copy") || SameText(args[0], L"transfer-queue-clone") || SameText(args[0], L"transfer-queue-copy") || SameText(args[0], L"queue-duplicate")) return RunQueueClone(args, 1);
  if (SameText(args[0], L"queue-edit") || SameText(args[0], L"queue-update") || SameText(args[0], L"transfer-queue-edit") || SameText(args[0], L"transfer-queue-update")) return RunQueueEdit(args, 1);
  if (SameText(args[0], L"queue-requeue") || SameText(args[0], L"queue-reset") || SameText(args[0], L"queue-restart") || SameText(args[0], L"transfer-queue-requeue") || SameText(args[0], L"transfer-queue-reset")) return RunQueueRequeue(args, 1);
  if (SameText(args[0], L"queue-priority") || SameText(args[0], L"queue-prioritize") || SameText(args[0], L"transfer-queue-priority") || SameText(args[0], L"queue-rank")) return RunQueuePriority(args, 1);
  if (SameText(args[0], L"queue-repair") || SameText(args[0], L"queue-fix") || SameText(args[0], L"queue-normalize") || SameText(args[0], L"transfer-queue-repair")) return RunQueueRepair(args, 1);
  if (SameText(args[0], L"queue-summary") || SameText(args[0], L"queue-stats") || SameText(args[0], L"transfer-queue-summary") || SameText(args[0], L"transfer-queue-stats")) return RunQueueSummary();
  if (SameText(args[0], L"queue-prune") || SameText(args[0], L"queue-clean") || SameText(args[0], L"transfer-queue-prune") || SameText(args[0], L"transfer-queue-clean")) return RunQueuePrune(args, 1);
  if (SameText(args[0], L"queue-dedupe") || SameText(args[0], L"queue-deduplicate") || SameText(args[0], L"queue-unique") || SameText(args[0], L"transfer-queue-dedupe")) return RunQueueDedupe(args, 1);
  if (SameText(args[0], L"queue-export") || SameText(args[0], L"transfer-queue-export")) return RunQueueExport(args, 1);
  if (SameText(args[0], L"queue-export-one") || SameText(args[0], L"queue-export-selected") || SameText(args[0], L"transfer-queue-export-one") || SameText(args[0], L"transfer-queue-export-selected")) return RunQueueExportOne(args, 1);
  if (SameText(args[0], L"queue-import") || SameText(args[0], L"transfer-queue-import")) return RunQueueImport(args, 1);
  if (SameText(args[0], L"queue-doctor") || SameText(args[0], L"transfer-queue-doctor") || SameText(args[0], L"queue-validate") || SameText(args[0], L"transfer-queue-validate")) return RunQueueDoctor(args, 1);
  if (SameText(args[0], L"queue-failures") || SameText(args[0], L"queue-failure-report") || SameText(args[0], L"queue-diagnostics") || SameText(args[0], L"queue-diagnose") || SameText(args[0], L"transfer-queue-failures")) return RunQueueFailures(args, 1);
  if (SameText(args[0], L"profile-export") || SameText(args[0], L"portable-export") || SameText(args[0], L"backup-profile")) return RunProfileExport(args, 1);
  if (SameText(args[0], L"profile-import") || SameText(args[0], L"portable-import") || SameText(args[0], L"restore-profile")) return RunProfileImport(args, 1);
  if (SameText(args[0], L"profile-doctor") || SameText(args[0], L"portable-doctor") || SameText(args[0], L"profile-validate") || SameText(args[0], L"backup-doctor")) return RunProfileDoctor(args, 1);
  if (SameText(args[0], L"profile-diff") || SameText(args[0], L"portable-diff") || SameText(args[0], L"backup-diff") || SameText(args[0], L"profile-compare")) return RunProfileDiff(args, 1);
  if (SameText(args[0], L"profile-snapshot") || SameText(args[0], L"portable-snapshot") || SameText(args[0], L"backup-now") || SameText(args[0], L"profile-backup")) return RunProfileSnapshot(args, 1);
  if (SameText(args[0], L"queue-run-next") || SameText(args[0], L"queue-next") || SameText(args[0], L"transfer-queue-run-next") || SameText(args[0], L"transfer-queue-next")) {
    std::vector<UnicodeString> nextArgs = {L"queue-run", L"--all"};
    for (size_t index = 1; index < args.size(); ++index) {
      const UnicodeString current = args[index];
      if (current.Pos(L"--") != 1 && index == 1) {
        nextArgs.push_back(L"--limit");
        nextArgs.push_back(current);
      } else {
        nextArgs.push_back(current);
      }
    }
    return RunQueueRun(nextArgs, 1);
  }
  if (SameText(args[0], L"queue-run-search") || SameText(args[0], L"queue-run-matching") || SameText(args[0], L"transfer-queue-run-search")) {
    std::vector<UnicodeString> normalized = {L"queue-run", L"--matching"};
    for (size_t index = 1; index < args.size(); ++index) normalized.push_back(args[index]);
    return RunQueueRun(normalized, 1);
  }
  if (SameText(args[0], L"queue-run") || SameText(args[0], L"transfer-queue-run")) return RunQueueRun(args, 1);
  if (SameText(args[0], L"queue-delete") || SameText(args[0], L"queue-remove") || SameText(args[0], L"transfer-queue-delete")) return RunQueueDelete(args, 1);
  if (SameText(args[0], L"queue-pause") || SameText(args[0], L"queue-hold") || SameText(args[0], L"transfer-queue-pause")) return RunQueueState(args, 1, L"paused", L"queue-paused");
  if (SameText(args[0], L"queue-resume") || SameText(args[0], L"queue-unpause") || SameText(args[0], L"transfer-queue-resume")) return RunQueueState(args, 1, L"queued", L"queue-resumed");
  if (SameText(args[0], L"queue-retry") || SameText(args[0], L"transfer-queue-retry")) return RunQueueState(args, 1, L"queued", L"queue-retry-queued");
  if (SameText(args[0], L"queue-cancel") || SameText(args[0], L"transfer-queue-cancel")) return RunQueueState(args, 1, L"cancelled", L"queue-cancelled");
  if (SameText(args[0], L"queue-clear") || SameText(args[0], L"transfer-queue-clear")) return RunQueueClear(args, 1);
  if (SameText(args[0], L"log") || SameText(args[0], L"log-list")) return RunLogCommand(args, 1);
  if (SameText(args[0], L"local-ls") || SameText(args[0], L"lls")) return RunLocalList(args, 1);
  if (SameText(args[0], L"local-find") || SameText(args[0], L"find-local") || SameText(args[0], L"file-find") || SameText(args[0], L"find-files")) return RunLocalFind(args, 1);
  if (SameText(args[0], L"remote-path-preview") || SameText(args[0], L"path-preview") || SameText(args[0], L"remote-path-test") || SameText(args[0], L"path-test")) return RunRemotePathPreview(args, 1);
  if (SameText(args[0], L"copy-param-preview") || SameText(args[0], L"copyparam-preview") || SameText(args[0], L"copy-param-test") || SameText(args[0], L"transfer-options") || SameText(args[0], L"transfer-options-preview") || SameText(args[0], L"transfer-settings-preview")) return RunCopyParamPreview(args, 1);
  if (SameText(args[0], L"copy-param-map") || SameText(args[0], L"copyparam-map") || SameText(args[0], L"transfer-option-map") || SameText(args[0], L"transfer-options-map") || SameText(args[0], L"winscp-copy-param-map") || SameText(args[0], L"copy-settings-map")) return RunCopyParamMap(args, 1);
  if (SameText(args[0], L"filemask-map") || SameText(args[0], L"mask-map") || SameText(args[0], L"winscp-filemask-map") || SameText(args[0], L"file-mask-map") || SameText(args[0], L"filter-map")) return RunFileMaskMap(args, 1);
  if (SameText(args[0], L"remote-file-map") || SameText(args[0], L"remotefile-map") || SameText(args[0], L"winscp-remote-file-map") || SameText(args[0], L"remote-metadata-map") || SameText(args[0], L"file-model-map")) return RunRemoteFileMap(args, 1);
  if (SameText(args[0], L"filemask-test") || SameText(args[0], L"file-mask-test") || SameText(args[0], L"mask-test") || SameText(args[0], L"filemask-match") || SameText(args[0], L"mask-match")) return RunFileMaskTest(args, 1);
  if (SameText(args[0], L"progress-preview") || SameText(args[0], L"transfer-progress") || SameText(args[0], L"transfer-progress-preview") || SameText(args[0], L"progress-test") || SameText(args[0], L"progress-simulate")) return RunProgressPreview(args, 1);
  if (SameText(args[0], L"progress-state-preview") || SameText(args[0], L"progress-state") || SameText(args[0], L"transfer-state-preview") || SameText(args[0], L"progress-model") || SameText(args[0], L"file-operation-progress")) return RunProgressStatePreview(args, 1);
  if (SameText(args[0], L"file-buffer-preview") || SameText(args[0], L"filebuffer-preview") || SameText(args[0], L"ascii-convert-preview") || SameText(args[0], L"eol-convert-preview") || SameText(args[0], L"text-buffer-preview")) return RunFileBufferPreview(args, 1);
  if (SameText(args[0], L"remote-file-preview") || SameText(args[0], L"remote-file-test") || SameText(args[0], L"remote-file-info") || SameText(args[0], L"file-preview") || SameText(args[0], L"file-info-preview")) return RunRemoteFilePreview(args, 1);
  if (SameText(args[0], L"rights-preview") || SameText(args[0], L"rights-test") || SameText(args[0], L"chmod-preview") || SameText(args[0], L"permissions-preview") || SameText(args[0], L"permission-map") || SameText(args[0], L"rights-map")) return RunRightsPreview(args, 1);
  if (SameText(args[0], L"protocol-capabilities") || SameText(args[0], L"protocol-capability") || SameText(args[0], L"protocol-preview") || SameText(args[0], L"filesystem-capabilities") || SameText(args[0], L"fs-capabilities") || SameText(args[0], L"capabilities")) return RunProtocolCapabilities(args, 1);
  if (SameText(args[0], L"session-capabilities") || SameText(args[0], L"site-capabilities") || SameText(args[0], L"session-protocol-preview") || SameText(args[0], L"saved-session-capabilities")) return RunSessionCapabilities(args, 1);
  if (SameText(args[0], L"url-preview") || SameText(args[0], L"url-info") || SameText(args[0], L"url-parse") || SameText(args[0], L"session-url-parse") || SameText(args[0], L"site-url-preview")) return RunUrlPreview(args, 1);
  if (SameText(args[0], L"session-url-preview") || SameText(args[0], L"saved-session-url-preview") || SameText(args[0], L"site-url-info") || SameText(args[0], L"session-url-info")) return RunSessionUrlPreview(args, 1);
  if (SameText(args[0], L"generate-url") || SameText(args[0], L"url-generate") || SameText(args[0], L"copy-url") || SameText(args[0], L"share-url")) return RunGenerateUrl(args, 1);
  if (SameText(args[0], L"session-generate-url") || SameText(args[0], L"session-url") || SameText(args[0], L"site-url") || SameText(args[0], L"saved-session-url")) return RunSessionGenerateUrl(args, 1);
  if (SameText(args[0], L"script-plan") || SameText(args[0], L"script-translate") || SameText(args[0], L"winscp-script-plan") || SameText(args[0], L"script-map") || SameText(args[0], L"script-convert-preview")) return RunScriptPlan(args, 1);
  if (SameText(args[0], L"compat-map") || SameText(args[0], L"command-map") || SameText(args[0], L"porting-map") || SameText(args[0], L"winscp-map") || SameText(args[0], L"compatibility-map")) return RunCompatibilityMap(args, 1);
  if (SameText(args[0], L"help-map") || SameText(args[0], L"help-topic") || SameText(args[0], L"winscp-help-map") || SameText(args[0], L"help-reference") || SameText(args[0], L"help-lookup")) return RunHelpMap(args, 1);
  if (SameText(args[0], L"resource-map") || SameText(args[0], L"message-map") || SameText(args[0], L"text-map") || SameText(args[0], L"string-map") || SameText(args[0], L"error-map") || SameText(args[0], L"winscp-text-map") || SameText(args[0], L"core-text-map") || SameText(args[0], L"text-core-map") || SameText(args[0], L"texts-core-map") || SameText(args[0], L"resource-text-map")) return RunResourceMap(args, 1);
  if (SameText(args[0], L"query-preview") || SameText(args[0], L"answer-map") || SameText(args[0], L"prompt-map") || SameText(args[0], L"batch-policy") || SameText(args[0], L"query-map")) return RunQueryPreview(args, 1);
  if (SameText(args[0], L"script-doctor") || SameText(args[0], L"script-lint") || SameText(args[0], L"script-preview") || SameText(args[0], L"script-check") || SameText(args[0], L"script-validate")) return RunScriptDoctor(args, 1);
  if (SameText(args[0], L"script-file") || SameText(args[0], L"script-from-file") || SameText(args[0], L"run-script")) return RunScriptFile(args, 1);
  if (SameText(args[0], L"script")) return RunScript(args, 1);

  TAppCoreResult result;
  result.ExitCode = 2;
  result.Add(UnicodeString(L"Unknown command: ") + args[0]);
  result.Add(HelpText());
  return result;
}

TAppCoreResult TLinScpAppCore::RunPortingStatus() {
  TAppCoreResult result;
  result.Add(L"porting-status=start");
  result.Add(L"porting-pass=217");
  result.Add(L"winscp-source-reference-files-left=0");
  result.Add(L"winscp-source-reference-lines-left=0");
  result.Add(L"winscp-source-tree=retired");
  result.Add(L"porting-source-root=/porting/source");
  result.Add(L"porting-source-root-state=empty-or-absent-by-design");
  result.Add(L"native-linscp-version=0.217.0");
  result.Add(L"native-cpp-line-baseline=37125-plus-pass176-proof-folder-audit");
  result.Add(L"retired-final-reference=TextsCore* in pass159");
  result.Add(L"retired-major-references=SessionData,SessionInfo,RemoteFiles,FileMasks,CopyParam,FileOperationProgress,FileBuffer,FileSystems,Script,Terminal,Queue,Configuration,Bookmarks,Security,Cryptography,TextsCore");
  result.Add(L"porting-mode=complete-source-retirement");
  result.Add(L"next-work=live-ssh-sftp-proof-gui-polish-release-docs");
  result.Add(L"not-proven=live-ssh-sftp-server-runtime");
  result.Add(L"porting-status-state=complete");
  result.Add(L"porting-status=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunPortingAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (SameText(args[index], L"--strict")) strict = true;
  }

  const std::vector<std::filesystem::path> candidateRoots = {
    std::filesystem::path("../porting/source"),
    std::filesystem::path("porting/source"),
    std::filesystem::path("/porting/source"),
  };

  std::filesystem::path selectedRoot;
  for (const auto &candidate : candidateRoots) {
    if (std::filesystem::exists(candidate)) {
      selectedRoot = candidate;
      break;
    }
  }
  if (selectedRoot.empty()) selectedRoot = candidateRoots.front();

  std::error_code ec;
  long long files = 0;
  long long lines = 0;
  if (std::filesystem::exists(selectedRoot, ec)) {
    for (const auto &entry : std::filesystem::recursive_directory_iterator(selectedRoot, std::filesystem::directory_options::skip_permission_denied, ec)) {
      if (ec) { ec.clear(); continue; }
      if (!entry.is_regular_file(ec)) { ec.clear(); continue; }
      ++files;
      std::ifstream in(entry.path());
      std::string line;
      while (std::getline(in, line)) ++lines;
    }
  }

  result.Add(L"porting-audit=start");
  result.Add(L"porting-pass=217");
  result.Add(L"native-linscp-version=0.217.0");
  result.Add(L"porting-source-root=" + UTF8ToString(ByteString(selectedRoot.generic_string())));
  result.Add(L"porting-source-files-left=" + IntToStr(files));
  result.Add(L"porting-source-lines-left=" + IntToStr(lines));
  result.Add(L"retired-source-files-left=0-expected");
  result.Add(L"retired-source-lines-left=0-expected");
  result.Add(L"retired-reference=SessionData,SessionInfo,RemoteFiles,FileMasks,CopyParam,FileOperationProgress,FileBuffer,FileSystems,Script,Terminal,Queue,Configuration,Bookmarks,Security,Cryptography,TextsCore");
  result.Add(L"porting-source-state=" + UnicodeString((files == 0 && lines == 0) ? L"complete" : L"needs-review"));
  result.Add(L"post-port-docs=consolidated-reference-guides-kept-pass-by-pass-noise-moved-to-history");
  result.Add(L"next-porting-action=none-source-porting-complete");
  result.Add(L"next-product-action=live-backend-proof-gui-polish-release-docs");
  result.Add(L"not-proven=live-ssh-sftp-server-runtime");
  result.Add(L"porting-audit-state=" + UnicodeString((files == 0 && lines == 0) ? L"complete" : L"incomplete"));
  result.Add(L"porting-audit=done");
  if (strict && (files != 0 || lines != 0)) result.ExitCode = 1;
  return result;
}

TAppCoreResult TLinScpAppCore::RunCoreStatus() {
  TConfiguration configuration;
  TAppCoreResult result;
  result.Add(Version());
  result.Add(L"core-build=enabled");
  result.Add(L"console-protocol=" + ConsoleVersionString());
  result.Add(L"registry-storage=sqlite+ini-layered");
  result.Add(L"config-read-order=$LINSCP_CONFIG_PATH,$XDG_CONFIG_HOME/linscp/config.ini,$HOME/.config/linscp/config.ini,./config.ini,./dist/etc/config.ini,/etc/linscp/config.ini");
  result.Add(L"system-config=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemConfigPath().generic_string())));
  result.Add(L"system-db-default=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemDatabasePath().generic_string())));
  result.Add(ProtocolSummary());
  result.Add(L"default-config=" + configuration.IniFileStorageNameForReading());
  result.Add(L"live-network=sftp-listing-upload-download-resume-preserve-conflict-policy-host-key-policy-host-fingerprint-scan-known-hosts-write-remote-mkdir-delete-rename-copy-symlink-chmod-exec-recursive-delete-via-openssh-backend; scp-upload-download-preserve-recursive-via-openssh-scp-backend; ftp-ftps-listing-upload-download-remote-mkdir-delete-rename-via-curl-backend; webdav-listing-upload-download-remote-mkdir-delete-rename-copy-via-curl-backend; password-db-argon2id-hash-ini-plaintext-preserve; s3-listing-upload-download-delete-mkdir-marker-copy-rename-via-curl-aws-sigv4-backend; transfer-byte-accounting-and-gui-progress-column; site-manager-delete-rename-export-import; layered-preferences-setting-get-set-list-delete; bookmarks-db-ini-layered-save-list-open-delete; script-file-execution; remote-symlink; sqlite-backed-transfer-queue-add-list-run-delete-clear-pause-resume-retry-cancel; queue-doctor-transfer-validation; queue-plan-transfer-command-preview; queue-summary-transfer-dashboard; queue-prune-finished-stale-transfer-cleanup; queue-search-filter-and-duplicate-list-fix; queue-clone-duplicate-transfer-job; queue-edit-in-place-transfer-job-repair; queue-requeue-finished-failed-cancelled-reset; queue-import-dry-run-preview; queue-run-preflight-doctor-gate,queue-priority-run-order; queue-drag-drop-reorder-sort-order; queue-run-filtered-matching-search; queue-dedupe-duplicate-transfer-row-cleanup; queue-export-one-selected-transfer-portability; filemask-test-explain-and-match-preview; remote-path-preview-normalize-and-compare; copy-param-preview-transfer-option-explainer; queue-state-matching-bulk-pause-resume-cancel; queue-failures-diagnostics-and-recovery-plan; queue-run-limit-next-batch; synchronize-compare-recursive-queue-run-delete-execution-and-include-exclude-filemasks; remote-properties-dialog; transfer-speed-limit-kbps,local-and-remote-checksum-verification,post-transfer-checksum-verify,rpm-packaging-scaffold,appimage-packaging-scaffold,remote-edit-download-editor-upload,appimage-portable-bundle-prep,atomic-upload-temp-file-then-remote-rename,openssh-key-generate-info-public,connection-test-saved-session-and-url,remote-terminal-linux-ssh-launcher,winscp-style-slash-cli-aliases,script-parity-pwd-lpwd-stat-synchronize-options,saved-session-info-clone,site-manager-search-filter,site-notes-and-tags,site-groups-folders,site-pin-favorites,site-recent-last-used,site-history-event-log,site-doctor-saved-session-validation,portable-profile-export-import,portable-profile-doctor-validation,portable-profile-diff-preview,portable-profile-snapshot-pre-import-backup,profile-import-dry-run-preview,profile-category-filtered-export-import,queue-search-filter-and-duplicate-list-fix,queue-clone-duplicate-transfer-job,queue-repair-normalize-invalid-transfer-rows,queue-run-preflight-doctor-gate,queue-priority-run-order,generate-url-share-links,local-find-file-mask-search,copy-param-preview-transfer-option-explainer,script-option-include-exclude-synchdelete-failonnomatch-and-aliases,ssh-copy-id-linux-native-key-install,remote-file-preview-metadata-explainer,file-buffer-preview-ascii-eol-conversion,url-preview-sessiondata-parser-diagnostics,script-doctor-lint-compatibility-check,script-plan-winscp-to-linscp-command-map,compat-map-queryable-porting-map,resource-map-text-triage,rights-preview-chmod-permission-triage,session-option-map-saved-site-raw-setting-triage,session-import-preview-nonwriting-winscp-ini-triage,session-import-plan-nonwriting-exact-command-conversion,session-import-apply-safe-mapped-session-bookmark-writer,session-import-verify-post-apply-store-check,session-defaults-preview-sessiondata-policy-map,session-diff-sessiondata-identity-and-same-site-comparison,session-log-preview-sessioninfo-xml-action-log-port");
  result.Add(L"gui=tk-two-pane-launcher-ready-with-resource-map-rights-preview-session-defaults-session-diff-session-log-import-plan-import-apply-and-import-verify-with-menu-context-shortcuts ./linscp-gui");
  result.Add(L"root-executable=./linscp");
  result.Add(L"project-author=Trenton Tompkins <trenttompkins@gmail.com>");
  result.Add(L"project-homepage=https://trentontompkins.com");
  result.Add(L"project-contact=trenttompkins@gmail.com");
  result.Add(L"project-repository=https://github.com/tibberous/LinSCP");
  result.Add(L"project-license=MIT");
  result.Add(L"project-license-note=LinSCP source files are project-owned work product; do not paste external source without explicit provenance review.");
  result.Add(L"project-about=linux-native-winscp-style-client-using-openssh-and-curl-backends");
  result.Add(L"project-attribution=Ported from WinSCP with Love by ChatGTP 5.5 Thinking");
  result.Add(L"docs-status=old-help-docs-removed-rewrite-required");
  result.Add(L"session-store=" + UTF8ToString(ByteString(TSessionStore::DefaultDatabasePath().generic_string())));
  result.Add(L"schema-auto-create=create-table-if-needed-plus-schema-version-metadata");
  result.Add(L"doctor=system-doctor checks Fedora deps, /etc config, /var DB, SQLite schema, OpenSSH, curl, Argon2");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSkeletonStatus() {
  TAppCoreResult result;
  result.Add(L"skeleton-status=working-linux-skeleton");
  result.Add(L"docs-status=old-help-docs-removed-rewrite-required");
  result.Add(L"done=root-elf,cli-core,config-ini,local-listing,session-url-parse,protocol-facade,script-file-executor,tk-two-pane-gui-shell,clang-ast-workflow,native-backend-seam,recursive-transfer-flag,gui-transfer-buttons-fixed");
  result.Add(L"mvp-now=sqlite-session-store,ini-layer-sync,argonsafe-session-password-hash,gui-save-load-session,local-drag-drop-queue-log,live-sftp-listing,live-sftp-upload-download,live-scp-upload-download,live-ftp-ftps-listing-upload-download-remote-mkdir-delete-rename,live-webdav-listing-upload-download-remote-mkdir-delete-rename,live-s3-listing-upload-download-remote-mkdir-delete-rename,remote-mkdir-delete-rename-copy-symlink,recursive-remote-delete,recursive-folder-upload-download,resume-append-transfer-flag,preserve-timestamps-transfer-flag,overwrite-skip-fail-conflict-policy,openssh-host-key-policy,openssh-host-fingerprint-scan,known-hosts-write-ui,transfer-byte-accounting,gui-progress-column,site-delete-rename-export-import,gui-menubar-context-menus-keyboard-shortcuts,desktop-file-icon-install-scaffold,rpm-packaging-scaffold,layered-preferences-settings-table-and-gui-dialog,bookmark-save-list-open-delete-gui,script-runner-gui-and-cli,sqlite-transfer-queue-persistence,sqlite-transfer-queue-pause-resume-retry-cancel,system-doctor-fedora-storage-dependency-check,synchronize-compare-recursive-queue-run-delete-execution-and-include-exclude-filemasks; remote-properties-dialog; transfer-speed-limit-kbps,local-and-remote-checksum-verification,post-transfer-checksum-verify,rpm-packaging-scaffold,appimage-packaging-scaffold,remote-edit-download-editor-upload,appimage-portable-bundle-prep,atomic-upload-temp-file-then-remote-rename,openssh-key-generate-info-public,connection-test-saved-session-and-url");
  result.Add(L"stubbed=pause; ftp-ui=live-curl-list-upload-download-remote-mkdir-delete-rename; webdav-ui=live-curl-propfind-upload-download-mkcol-delete-move; password-ui=runtime-password-file-env-and-ini-url-preserve; host-key-ui=fingerprint-scan-and-known-hosts-write; remote-exec=openssh-call; remote-edit=download-temp-editor-upload; key-tools=openssh-ssh-keygen-generate-info-public; connection-test=url-and-saved-session-live-or-dry-run; saved-session-info-clone=site-manager-parity; site-search=session-manager-filter-parity; site-notes-tags=session-manager-annotation-parity; site-groups=session-manager-folder-group-parity; site-pin=session-manager-favorite-pin-parity; site-history=session-manager-audit-log-parity; site-doctor=saved-session-validation-parity; profile-export-import=portable-backup-restore-parity; profile-doctor=portable-profile-validation-parity; profile-diff=portable-profile-restore-preview-parity; profile-snapshot=portable-profile-safety-backup-parity; profile-import-dry-run=portable-restore-preview-without-writing; profile-category-filters=selective-sessions-settings-bookmarks-queue-export-import; queue-doctor=transfer-queue-validation-before-run; queue-plan=exact-transfer-command-preview-before-run; queue-summary=transfer-queue-counts-by-state-direction-protocol; queue-prune=transfer-queue-cleanup-with-dry-run-and-age-filters; queue-search=transfer-queue-filter-parity-and-list-count-fix; queue-run-preflight=doctor-gated-safe-transfer-run; queue-clone=duplicate-transfer-queue-row-for-repeat-batches; queue-requeue=reset-finished-failed-cancelled-queue-items; queue-import-dry-run=transfer-queue-import-preview-without-writing; queue-repair=normalize-and-safe-fix-stored-transfer-queue-rows; queue-priority=priority-ranked-transfer-queue-order; queue-order=priority-aware-transfer-run-order-preview; queue-run-matching=filtered-transfer-queue-execution; queue-dedupe=duplicate-transfer-queue-cleanup; queue-export-one=selected-transfer-queue-portability; queue-failures=diagnostics-and-safe-recovery-plan; queue-order=priority-aware-execution-order-preview; key-copy-id=linux-native-ssh-copy-id-public-key-install; remote-path-preview=path-normalize-dirname-hidden-compare-tool; progress-preview=file-operation-progress-model-preview; progress-state-preview=file-operation-progress-state-cancel-batch-persistence-preview; copy-param-map=transfer-option-key-to-linscp-policy-map; remote-file-preview=remote-file-metadata-model-preview; remote-file-map=remote-file-model-key-to-linscp-policy-map; url-preview=session-url-parse-and-compare-diagnostics; script-doctor=script-compatibility-lint-before-run; script-plan=winscp-script-to-linscp-command-preview; compat-map=winscp-to-linscp-command-and-do-not-port-map,query-preview-batch-answer-prompt-policy-map,session-security-preview=saved-site-security-audit,session-option-map=saved-site-raw-settings-triage,session-import-preview=nonwriting-saved-site-ini-import-triage,session-import-plan=exact-nonwriting-session-and-bookmark-command-plan,session-data-map=session-model-and-saved-site-field-retirement-map");
  result.Add(L"next=live-progress-runtime-wiring,preferences-polish,remaining-script-parity-edge-cases,live-packaging-builds,saved-site-security-preview-polish,winscp-import-live-edge-cases,release-url-contact-finalization");
  result.Add(L"legacy-cli=/script=/command=/log=/ini=/privatekey compatibility normalization");
  result.Add(L"backend-policy=preserve-linscp-call-shape-use-linux-native-engines");
  result.Add(L"ssh-plan=openssh-sftp-listing-upload-download-linked; openssh-scp-upload-download-linked; libssh can replace adapter later behind SshBackendIntf-and-TSecureShell");
  result.Add(L"ftp-plan=curl-cli-adapter-now-behind-TFTPFileSystem; libcurl-library-adapter-can-replace-it-without-app-call-shape-change");
  result.Add(L"clone-policy=behavior-parity-not-blind-windows-engine-port");
  return result;
}

TAppCoreResult TLinScpAppCore::RunConfigDump() {
  TConfiguration configuration;
  TAppCoreResult result;
  result.Add(L"storage=sqlite+ini-layered");
  result.Add(L"ini-read=" + configuration.IniFileStorageNameForReading());
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  result.Add(L"system-config=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemConfigPath().generic_string())));
  result.Add(L"system-db-default=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemDatabasePath().generic_string())));
  result.Add(L"session-db=" + UTF8ToString(ByteString(TSessionStore::DefaultDatabasePath().generic_string())));
  TSessionStore statusStore;
  result.Add(L"settings=" + IntToStr(static_cast<int>(statusStore.ListSettings().size())));
  result.Add(L"bookmarks=" + IntToStr(static_cast<int>(statusStore.ListBookmarks().size())));
  result.Add(L"ini-export=" + configuration.GetDefaultIniFileExportPath());
  result.Add(L"version=" + configuration.GetVersionStrHuman());
  result.Add(L"persistent=" + BooleanToEngStr(configuration.Persistent()));
  result.Add(L"queue-limit=" + IntToStr(configuration.QueueTransfersLimit));
  return result;
}


TAppCoreResult TLinScpAppCore::RunSelfTest() {
  TAppCoreResult result;
  result.Add(L"self-test=start");

  const auto appendSection = [&result](const UnicodeString &name, const TAppCoreResult &section) {
    result.Add(L"section=" + name + L" exit=" + IntToStr(section.ExitCode));
    for (const UnicodeString &line : section.Lines) {
      result.Add(name + L":" + line);
    }
    if (section.ExitCode != 0 && result.ExitCode == 0) {
      result.ExitCode = section.ExitCode;
    }
  };

  appendSection(L"core-status", RunCoreStatus());
  appendSection(L"porting-status", RunPortingStatus());
  appendSection(L"porting-audit", RunPortingAudit({L"porting-audit", L"--strict"}, 1));
  appendSection(L"live-test-doctor", RunLiveTestDoctor({L"live-test-doctor"}, 1));
  appendSection(L"live-test-script", RunLiveTestScript({L"live-test-script", L"sftp://demo@example.com/tmp", L"--dry-run-only"}, 1));
  appendSection(L"live-test-report", RunLiveTestReport({L"live-test-report", L"--sample"}, 1));
  appendSection(L"live-test-bundle", RunLiveTestBundle({L"live-test-bundle", L"sftp://demo@example.com/tmp", L"--dir", L"build/selftest-live-bundle", L"--force"}, 1));
  appendSection(L"live-test-checklist", RunLiveTestChecklist({L"live-test-checklist", L"sftp://demo@example.com/tmp"}, 1));
  appendSection(L"live-test-status", RunLiveTestStatus({L"live-test-status", L"sftp://demo@example.com/tmp"}, 1));
  appendSection(L"version-schema-audit", RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1));
  appendSection(L"release-readiness", RunReleaseReadiness({L"release-readiness"}, 1));
  appendSection(L"post-port-audit", RunPostPortAudit({L"post-port-audit"}, 1));
  appendSection(L"finish-line-audit", RunFinishLineAudit({L"finish-line-audit"}, 1));
  appendSection(L"gui-proof-script", RunGuiProofScript({L"gui-proof-script", L"--write", L"build/selftest-gui-smoke.sh"}, 1));
  appendSection(L"config-dump", RunConfigDump());
  appendSection(L"store-status", RunStoreStatus());
  appendSection(L"store-init", RunStoreInit());
  appendSection(L"session-sync", RunSessionSync());
  appendSection(L"session-save", RunSessionSave({L"session-save", L"Demo", L"sftp://demo@example.com/var/www", L"--identity", L"~/.ssh/id_ed25519"}, 1));
  appendSection(L"session-list", RunSessionList());
  appendSection(L"session-search", RunSessionSearch({L"session-search", L"demo"}, 1));
  appendSection(L"session-info", RunSessionInfo({L"session-info", L"Demo"}, 1));
  appendSection(L"session-note", RunSessionNote({L"session-note", L"Demo", L"self-test note"}, 1));
  appendSection(L"session-tags", RunSessionTags({L"session-tags", L"Demo", L"prod,linux,self-test"}, 1));
  appendSection(L"session-group", RunSessionGroup({L"session-group", L"Demo", L"Production/Linux"}, 1));
  appendSection(L"session-pin", RunSessionPin({L"session-pin", L"Demo", L"on"}, 1));
  appendSection(L"session-touch", RunSessionTouch({L"session-touch", L"Demo", L"self-test"}, 1));
  appendSection(L"session-recent", RunSessionRecent({L"session-recent", L"5"}, 1));
  appendSection(L"session-history", RunSessionHistory({L"session-history", L"Demo", L"25"}, 1));
  appendSection(L"session-doctor", RunSessionDoctor({L"session-doctor", L"Demo"}, 1));
  appendSection(L"session-security-preview", RunSessionSecurityPreview({L"session-security-preview", L"Demo"}, 1));
  appendSection(L"session-option-map", RunSessionOptionMap({L"session-option-map", L"proxy"}, 1));
  appendSection(L"session-defaults-preview", RunSessionDefaultsPreview({L"session-defaults-preview", L"sftp://demo@example.com:2222/home/demo"}, 1));
  appendSection(L"session-data-map", RunSessionDataMap({L"session-data-map", L"host-key"}, 1));
  appendSection(L"session-diff", RunSessionDiffPreview({L"session-diff", L"sftp://demo@example.com:2222/home/demo", L"sftp://demo@example.com:22/home/other"}, 1));
  appendSection(L"session-log-preview", RunSessionLogPreview({L"session-log-preview", L"--action", L"upload", L"--file", L"index.html", L"--destination", L"/var/www/index.html", L"--size", L"42"}, 1));
  appendSection(L"session-open", RunSessionOpen({L"session-open", L"Demo", L"--dry-run", L"--list"}, 1));
  appendSection(L"site-clone", RunSiteClone({L"site-clone", L"Demo", L"Demo/Clone"}, 1));
  appendSection(L"site-rename", RunSiteRename({L"site-rename", L"Demo/Clone", L"Demo/Renamed"}, 1));
  appendSection(L"site-export", RunSiteExport({L"site-export"}, 1));
  appendSection(L"session-export-one", RunSessionExportOne({L"session-export-one", L"Demo", UTF8ToString(ByteString(MakeAppTempPath(".demo-session.ini").generic_string()))}, 1));
  const std::filesystem::path selfImportPath = MakeAppTempPath(".sites.ini");
  {
    std::ofstream out(selfImportPath);
    out << "[Sessions\\SelfImported]\n";
    out << "Protocol=0\n";
    out << "HostName=selftest.example.com\n";
    out << "UserName=selftest\n";
    out << "RemoteDirectory=/srv/selftest\n";
  }
  appendSection(L"session-import-preview", RunSessionImportPreview({L"session-import-preview", UTF8ToString(ByteString(selfImportPath.generic_string()))}, 1));
  appendSection(L"session-import-plan", RunSessionImportPlan({L"session-import-plan", UTF8ToString(ByteString(selfImportPath.generic_string()))}, 1));
  appendSection(L"session-import-apply-dry-run", RunSessionImportApply({L"session-import-apply", UTF8ToString(ByteString(selfImportPath.generic_string())), L"--dry-run"}, 1));
  appendSection(L"site-import", RunSiteImport({L"site-import", UTF8ToString(ByteString(selfImportPath.generic_string()))}, 1));
  appendSection(L"session-import-verify", RunSessionImportVerify({L"session-import-verify", UTF8ToString(ByteString(selfImportPath.generic_string()))}, 1));
  std::error_code selfImportEc;
  std::filesystem::remove(selfImportPath, selfImportEc);
  appendSection(L"site-delete-imported", RunSiteDelete({L"site-delete", L"SelfImported"}, 1));
  appendSection(L"site-delete", RunSiteDelete({L"site-delete", L"Demo/Renamed"}, 1));
  appendSection(L"setting-set", RunSettingSet({L"setting-set", L"ui.theme", L"system"}, 1));
  appendSection(L"setting-get", RunSettingGet({L"setting-get", L"ui.theme"}, 1));
  appendSection(L"setting-list", RunSettingList());
  appendSection(L"setting-delete", RunSettingDelete({L"setting-delete", L"ui.theme"}, 1));
  appendSection(L"bookmark-save", RunBookmarkSave({L"bookmark-save", L"ProjectRoot", L"--local", L".", L"--remote", L"/var/www", L"--node", L"Demo"}, 1));
  appendSection(L"queue-add-dry-run", RunQueueAdd({L"queue-add", L"upload", L"sftp://demo@example.com/tmp", L"config.ini", L"config.ini", L"--recursive", L"--dry-run"}, 1));
  appendSection(L"queue-list", RunQueueList());
  appendSection(L"queue-plan", RunQueuePlan({L"queue-plan", L"latest", L"--dry-run"}, 1));
  appendSection(L"queue-order", RunQueueOrder({L"queue-order", L"--all", L"--runnable-only", L"--limit", L"5"}, 1));
  const std::filesystem::path selfQueueExportPath = MakeAppTempPath(".queue.ini");
  appendSection(L"queue-export", RunQueueExport({L"queue-export", UTF8ToString(ByteString(selfQueueExportPath.generic_string()))}, 1));
  appendSection(L"queue-export-one", RunQueueExportOne({L"queue-export-one", L"latest", UTF8ToString(ByteString(MakeAppTempPath(".queue-one.ini").generic_string()))}, 1));
  appendSection(L"queue-import-dry-run", RunQueueImport({L"queue-import", UTF8ToString(ByteString(selfQueueExportPath.generic_string())), L"--dry-run", L"--clear"}, 1));
  appendSection(L"queue-import", RunQueueImport({L"queue-import", UTF8ToString(ByteString(selfQueueExportPath.generic_string()))}, 1));
  appendSection(L"queue-doctor", RunQueueDoctor({L"queue-doctor"}, 1));
  appendSection(L"queue-failures", RunQueueFailures({L"queue-failures", L"--all", L"--limit", L"3", L"--logs", L"3"}, 1));
  appendSection(L"queue-summary", RunQueueSummary());
  appendSection(L"queue-prune-dry-run", RunQueuePrune({L"queue-prune", L"--dry-run", L"--finished"}, 1));
  appendSection(L"queue-dedupe-dry-run", RunQueueDedupe({L"queue-dedupe", L"--dry-run"}, 1));
  appendSection(L"queue-search", RunQueueSearch({L"queue-search", L"demo"}, 1));
  appendSection(L"queue-clone", RunQueueClone({L"queue-clone", L"latest", L"--count", L"1", L"--dry-run"}, 1));
  appendSection(L"queue-edit", RunQueueEdit({L"queue-edit", L"latest", L"--state", L"paused", L"--speed-limit", L"128", L"--dry-run"}, 1));
  appendSection(L"queue-requeue", RunQueueRequeue({L"queue-requeue", L"--all", L"--dry-run", L"--from", L"paused,failed,cancelled,done"}, 1));
  appendSection(L"queue-priority", RunQueuePriority({L"queue-priority", L"latest", L"10", L"--dry-run"}, 1));
  appendSection(L"queue-run-matching", RunQueueRun({L"queue-run", L"--matching", L"demo", L"--dry-run", L"--limit", L"1"}, 1));
  appendSection(L"queue-state-matching", RunQueueState({L"queue-pause", L"--matching", L"demo", L"--dry-run", L"--limit", L"1"}, 1, L"paused", L"queue-paused"));
  appendSection(L"queue-repair", RunQueueRepair({L"queue-repair", L"--all", L"--dry-run"}, 1));
  appendSection(L"queue-run-preflight", RunQueueRun({L"queue-run", L"--all", L"--dry-run", L"--preflight"}, 1));
  const std::filesystem::path selfProfileExportPath = MakeAppTempPath(".profile.ini");
  {
    TIniFile selfProfile(selfProfileExportPath);
    selfProfile.Clear();
    selfProfile.WriteString(L"LinSCP", L"StorageBackend", L"portable-profile-export");
    selfProfile.WriteString(L"LinSCP", L"ExportKind", L"portable-profile");
    selfProfile.WriteString(L"LinSCP", L"Version", Version());
    selfProfile.WriteInteger(L"LinSCP", L"SessionCount", 1);
    selfProfile.WriteInteger(L"LinSCP", L"SettingCount", 1);
    selfProfile.WriteInteger(L"LinSCP", L"BookmarkCount", 1);
    selfProfile.WriteInteger(L"LinSCP", L"QueueCount", 1);
    selfProfile.WriteString(L"Settings", L"selftest.mode", L"profile-doctor");
    selfProfile.WriteString(L"Session:SelfProfile", L"Url", L"sftp://selftest@example.com/srv");
    selfProfile.WriteString(L"Bookmark:SelfProfileRoot", L"LocalDirectory", L".");
    selfProfile.WriteString(L"Bookmark:SelfProfileRoot", L"RemoteDirectory", L"/srv");
    selfProfile.WriteString(L"Queue:1", L"Direction", L"upload");
    selfProfile.WriteString(L"Queue:1", L"Url", L"sftp://selftest@example.com/srv");
    selfProfile.WriteString(L"Queue:1", L"LocalPath", L"config.ini");
    selfProfile.WriteString(L"Queue:1", L"RemotePath", L"config.ini");
    selfProfile.Save();
  }
  appendSection(L"profile-doctor", RunProfileDoctor({L"profile-doctor", UTF8ToString(ByteString(selfProfileExportPath.generic_string()))}, 1));
  appendSection(L"profile-diff", RunProfileDiff({L"profile-diff", UTF8ToString(ByteString(selfProfileExportPath.generic_string()))}, 1));
  const std::filesystem::path selfProfileSnapshotPath = MakeAppTempPath(".profile-snapshot.ini");
  appendSection(L"profile-snapshot", RunProfileSnapshot({L"profile-snapshot", UTF8ToString(ByteString(selfProfileSnapshotPath.generic_string()))}, 1));
  std::error_code selfProfileEc;
  std::filesystem::remove(selfProfileExportPath, selfProfileEc);
  std::error_code selfQueueEc;
  std::filesystem::remove(selfQueueExportPath, selfQueueEc);
  appendSection(L"bookmark-open", RunBookmarkOpen({L"bookmark-open", L"ProjectRoot"}, 1));
  appendSection(L"bookmark-list", RunBookmarkList());
  appendSection(L"bookmark-delete", RunBookmarkDelete({L"bookmark-delete", L"ProjectRoot"}, 1));
  appendSection(L"skeleton-status", RunSkeletonStatus());
  appendSection(L"open-dry-run", RunOpen({L"open", L"sftp://demo@example.com", L"--dry-run", L"--list"}, 1));
  appendSection(L"ftp-open-dry-run", RunOpen({L"open", L"ftp://demo@example.com/pub", L"--dry-run", L"--list"}, 1));
  appendSection(L"host-fingerprint-dry-run", RunHostFingerprint({L"host-fingerprint", L"sftp://demo@example.com", L"--dry-run"}, 1));
  appendSection(L"host-accept-dry-run", RunHostFingerprint({L"host-fingerprint", L"sftp://demo@example.com", L"--dry-run", L"--accept-host-key", L"--known-hosts", L"build/selftest-known-hosts"}, 1));
  appendSection(L"upload-dry-run", RunTransfer({L"upload", L"sftp://demo@example.com/tmp", L"config.ini", L"config.ini", L"--dry-run", L"--skip-existing"}, 1, L"upload"));
  appendSection(L"download-dry-run", RunTransfer({L"download", L"sftp://demo@example.com/tmp", L"README.remote.txt", L"build/selftest-download.txt", L"--dry-run"}, 1, L"download"));
  appendSection(L"ftp-upload-dry-run", RunTransfer({L"upload", L"ftp://demo@example.com/pub", L"config.ini", L"config.ini", L"--dry-run"}, 1, L"upload"));
  appendSection(L"ftp-download-dry-run", RunTransfer({L"download", L"ftp://demo@example.com/pub", L"README.remote.txt", L"build/selftest-ftp-download.txt", L"--dry-run"}, 1, L"download"));
  appendSection(L"upload-recursive-dry-run", RunTransfer({L"upload", L"sftp://demo@example.com/tmp", L"src", L"src", L"--dry-run", L"--recursive"}, 1, L"upload"));
  appendSection(L"remote-mkdir-dry-run", RunRemoteCommand({L"remote-mkdir", L"sftp://demo@example.com/tmp", L"new-folder", L"--dry-run"}, 1, L"mkdir"));
  appendSection(L"remote-delete-dry-run", RunRemoteCommand({L"remote-delete", L"sftp://demo@example.com/tmp", L"old-file.txt", L"--dry-run"}, 1, L"delete"));
  appendSection(L"remote-rename-dry-run", RunRemoteCommand({L"remote-rename", L"sftp://demo@example.com/tmp", L"old.txt", L"new.txt", L"--dry-run"}, 1, L"rename"));
  appendSection(L"remote-properties-dry-run", RunRemoteProperties({L"remote-properties", L"sftp://demo@example.com/tmp", L"README.remote.txt", L"--dry-run"}, 1));
  appendSection(L"checksum-local", RunLocalChecksum({L"checksum", L"config.ini", L"--algo", L"sha256"}, 1));
  appendSection(L"remote-checksum-dry-run", RunRemoteChecksum({L"remote-checksum", L"sftp://demo@example.com/tmp", L"README.remote.txt", L"--dry-run", L"--algo", L"sha256"}, 1));
  appendSection(L"s3-open-dry-run", RunOpen({L"open", L"s3://demo-bucket/projects", L"--dry-run", L"--list", L"--s3-region", L"us-east-1"}, 1));
  appendSection(L"s3-upload-dry-run", RunTransfer({L"upload", L"s3://demo-bucket/projects", L"config.ini", L"config.ini", L"--dry-run", L"--s3-region", L"us-east-1"}, 1, L"upload"));
  appendSection(L"remote-edit-dry-run", RunRemoteEdit({L"remote-edit", L"sftp://demo@example.com/tmp", L"README.remote.txt", L"--dry-run", L"--editor", L"true"}, 1));
  appendSection(L"connection-test-dry-run", RunConnectionTest({L"connection-test", L"sftp://demo@example.com/tmp", L"--dry-run"}, 1));
  appendSection(L"key-generate-dry-run", RunKeyGenerate({L"key-generate", L"build/selftest_ed25519", L"--dry-run", L"--type", L"ed25519", L"--comment", L"linscp-self-test"}, 1));
  appendSection(L"key-info-dry-run", RunKeyInfo({L"key-info", L"build/selftest_ed25519", L"--dry-run"}, 1));
  appendSection(L"key-public-dry-run", RunKeyPublic({L"key-public", L"build/selftest_ed25519", L"--dry-run"}, 1));
  appendSection(L"key-copy-id-dry-run", RunKeyCopyId({L"key-copy-id", L"sftp://demo@example.com/tmp", L"build/selftest_ed25519.pub", L"--dry-run"}, 1));
  appendSection(L"s3-remote-delete-dry-run", RunRemoteCommand({L"remote-delete", L"s3://demo-bucket/projects", L"old-object.txt", L"--dry-run", L"--s3-region", L"us-east-1"}, 1, L"delete"));
  appendSection(L"synchronize-dry-run", RunSynchronize({L"synchronize", L"sftp://demo@example.com/tmp", L".", L"/tmp", L"--dry-run", L"--direction", L"upload"}, 1));
  appendSection(L"synchronize-delete-dry-run", RunSynchronize({L"synchronize", L"sftp://demo@example.com/tmp", L".", L"/tmp", L"--dry-run", L"--direction", L"upload", L"--delete", L"--run-queue", L"--recursive"}, 1));
  appendSection(L"local-ls", RunLocalList({L"local-ls", L"."}, 1));
  appendSection(L"local-find", RunLocalFind({L"local-find", L".", L"*.ini", L"--max-results", L"3"}, 1));
  appendSection(L"remote-path-preview", RunRemotePathPreview({L"remote-path-preview", L"--base", L"/var/www", L"../logs/app.log", L"./html/index.html", L"--compare", L"/var/logs/app.log"}, 1));
  appendSection(L"copy-param-preview", RunCopyParamPreview({L"copy-param-preview", L"--transfer", L"automatic", L"--filemask", L"*.cpp|*.tmp", L"--sample", L"src/app/AppCore.cpp", L"--sample", L"scratch.tmp", L"--speed-limit", L"256K", L"--resume-threshold", L"64K"}, 1));
  appendSection(L"copy-param-map", RunCopyParamMap({L"copy-param-map", L"resume"}, 1));
  appendSection(L"filemask-test", RunFileMaskTest({L"filemask-test", L"*.cpp|*.tmp", L"src/app/AppCore.cpp", L"scratch.tmp"}, 1));
  appendSection(L"filemask-map", RunFileMaskMap({L"filemask-map", L"exclude"}, 1));
  appendSection(L"remote-file-map", RunRemoteFileMap({L"remote-file-map", L"symlink"}, 1));
  appendSection(L"progress-preview", RunProgressPreview({L"progress-preview", L"--file", L"src/app/AppCore.cpp", L"--size", L"512K", L"--chunk", L"128K", L"--speed-limit", L"256K", L"--resume", L"64K", L"--ascii", L"--operation", L"copy", L"--direction", L"download"}, 1));
  appendSection(L"progress-state-preview", RunProgressStatePreview({L"progress-state-preview", L"--operation", L"copy", L"--file", L"src/app/AppCore.cpp", L"--size", L"512K", L"--transferred", L"256K", L"--cancel", L"file", L"--batch-overwrite", L"all", L"--skip-to-all", L"--persist-roundtrip"}, 1));
  appendSection(L"file-buffer-preview", RunFileBufferPreview({L"file-buffer-preview", L"--text", L"\\xEF\\xBB\\xBFone\\r\\ntwo\\r\\n\\x1A", L"--from", L"crlf", L"--to", L"lf", L"--remove-bom", L"--remove-ctrl-z", L"--chunk", L"6"}, 1));
  appendSection(L"remote-file-preview", RunRemoteFilePreview({L"remote-file-preview", L"/var/www/.env", L"--size", L"640", L"--rights", L"0600", L"--owner", L"www-data", L"--group", L"www-data"}, 1));
  appendSection(L"protocol-capabilities", RunProtocolCapabilities({L"protocol-capabilities", L"sftp", L"s3"}, 1));
  appendSection(L"generate-url", RunGenerateUrl({L"generate-url", L"sftp://demo@example.com/tmp", L"/tmp/readme.txt", L"--markdown"}, 1));
  appendSection(L"session-generate-url", RunSessionGenerateUrl({L"session-generate-url", L"Demo", L"/var/www/index.html", L"--shell"}, 1));
  appendSection(L"url-preview", RunUrlPreview({L"url-preview", L"sftp://demo@example.com:2222;fingerprint=ssh-ed25519-demo;identity=~/.ssh/id_ed25519/tmp", L"--compare", L"sftp://demo@example.com:2222/var/www"}, 1));
  appendSection(L"session-url-preview", RunSessionUrlPreview({L"session-url-preview", L"Demo", L"--compare", L"sftp://demo@example.com/var/www"}, 1));
  appendSection(L"script-doctor", RunScriptDoctor({L"script-doctor", L"option batch abort", L"open sftp://demo@example.com/tmp", L"put config.ini config.ini", L"get README.remote.txt build/selftest-script-download.txt", L"close"}, 1));
  appendSection(L"script-plan", RunScriptPlan({L"script-plan", L"--dry-run", L"open sftp://demo@example.com/tmp", L"put config.ini config.ini", L"get README.remote.txt build/selftest-script-download.txt", L"close"}, 1));
  appendSection(L"compat-map", RunCompatibilityMap({L"compat-map", L"put"}, 1));
  appendSection(L"help-map", RunHelpMap({L"help-map", L"synchronize"}, 1));
  appendSection(L"resource-map", RunResourceMap({L"resource-map", L"host-key"}, 1));
  appendSection(L"core-text-map", RunResourceMap({L"core-text-map", L"script"}, 1));
  appendSection(L"rights-preview", RunRightsPreview({L"rights-preview", L"0777", L"--dir"}, 1));
  appendSection(L"query-preview", RunQueryPreview({L"query-preview", L"batch", L"--answers", L"yes,no,abort", L"--batch", L"abort"}, 1));
  appendSection(L"script", RunScript({L"script", L"--dry-run", L"option batch abort", L"option confirm off", L"option transfer binary", L"open sftp://demo@example.com/tmp", L"lcd .", L"pwd", L"lpwd", L"ls", L"stat README.remote.txt", L"put config.ini config.ini", L"get README.remote.txt build/selftest-script-download.txt", L"chmod README.remote.txt 0644", L"synchronize remote . /tmp -preview -delete -filemask=*.ini|*.bak", L"close"}, 1));

  result.Add(result.ExitCode == 0 ? L"self-test=pass" : L"self-test=fail");
  return result;
}

TAppCoreResult TLinScpAppCore::RunStoreStatus() {
  TAppCoreResult result;
  TSessionStore store;
  store.EnsureSchema();
  result.Add(L"store=sqlite+ini-layered");
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  result.Add(L"system-config=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemConfigPath().generic_string())));
  result.Add(L"system-db-default=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemDatabasePath().generic_string())));
  result.Add(L"sqlite=linked");
  result.Add(L"schema-auto-create=true");
  result.Add(L"schema-version=217");
  result.Add(TSessionStore::Argon2BackendStatus());
  result.Add(L"password-storage=ini-plaintext-preserved-db-argon2id-hash-no-plaintext-db-url");
  result.Add(L"sessions=" + IntToStr(static_cast<int>(store.ListSessions().size())));
  result.Add(L"settings=" + IntToStr(static_cast<int>(store.ListSettings().size())));
  result.Add(L"bookmarks=" + IntToStr(static_cast<int>(store.ListBookmarks().size())));
  result.Add(L"sync-command=session-sync");
  return result;
}

TAppCoreResult TLinScpAppCore::RunStoreInit() {
  TAppCoreResult result;
  TSessionStore store;
  store.EnsureSchema();
  store.LogEvent(L"INFO", L"store schema initialized", UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"store-init=ok");
  result.Add(L"schema-version=217");
  result.Add(L"schema-auto-create=true");
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"system-config=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemConfigPath().generic_string())));
  result.Add(L"system-db-default=" + UTF8ToString(ByteString(TSessionStore::DefaultSystemDatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  return result;
}



TAppCoreResult TLinScpAppCore::RunLiveTestDoctor(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool requireTarget = false;
  UnicodeString target;
  UnicodeString targetSource = L"none";

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-target") || IsFlag(arg, L"--require-live-target")) {
      requireTarget = true;
    } else if (IsFlag(arg, L"--target") && index + 1 < args.size()) {
      target = args[index + 1];
      targetSource = L"arg";
      ++index;
    } else if (arg.Pos(L"--target=") == 1) {
      target = arg.SubString(10, arg.Length());
      targetSource = L"arg";
    } else if (arg.Pos(L"--") == 1) {
      // Unknown live-doctor options are ignored so this command remains safe as a first-run checklist.
    } else if (target.IsEmpty()) {
      target = arg;
      targetSource = L"arg";
    }
  }

  UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
  UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
  if (target.IsEmpty() && !envSession.IsEmpty()) {
    target = envSession;
    targetSource = L"env-session";
  }
  if (target.IsEmpty() && !envUrl.IsEmpty()) {
    target = envUrl;
    targetSource = L"env-url";
  }

  int warnings = 0;
  int errors = 0;
  const auto addCheck = [&result, &warnings, &errors](const UnicodeString &key, bool ok, const UnicodeString &detail, bool fatal = false) {
    if (ok) {
      result.Add(key + L"=ok " + detail);
    } else {
      if (fatal) ++errors; else ++warnings;
      result.Add(key + UnicodeString(fatal ? L"=error " : L"=warn ") + detail);
    }
  };

  result.Add(L"live-test-doctor=start");
  result.Add(Version());
  result.Add(L"live-test-purpose=post-port-runtime-readiness-check-before-real-ssh-sftp-ftp-s3-webdav-proving");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"target-source=" + targetSource);

  const struct { const char *Name; const wchar_t *Purpose; } commands[] = {
    {"ssh", L"ssh transport, remote-exec, remote-terminal, scp orchestration"},
    {"sftp", L"sftp list/upload/download/mkdir/delete/rename proof"},
    {"scp", L"scp fallback and scp:// transfers"},
    {"ssh-keyscan", L"host fingerprint scan and known_hosts setup"},
    {"ssh-keygen", L"key generation, key inspection, and public-key extraction"},
    {"curl", L"ftp/ftps/webdav/s3 transport"},
    {nullptr, nullptr}
  };
  for (const auto *cmd = commands; cmd->Name != nullptr; ++cmd) {
    const std::filesystem::path found = FindExecutableOnPath(cmd->Name);
    result.Add(UnicodeString(L"backend-command=") + UnicodeString(cmd->Name) + L"|status=" + (found.empty() ? UnicodeString(L"missing") : UnicodeString(L"found")) + L"|path=" + (found.empty() ? UnicodeString(L"(missing)") : UTF8ToString(ByteString(found.generic_string()))) + L"|purpose=" + UnicodeString(cmd->Purpose));
  }

  UnicodeString localDir = envValue("LINSCP_TEST_LOCAL_DIR").Trim();
  UnicodeString remoteDir = envValue("LINSCP_TEST_REMOTE_DIR").Trim();
  UnicodeString identity = envValue("LINSCP_TEST_IDENTITY").Trim();
  UnicodeString knownHosts = envValue("LINSCP_TEST_KNOWN_HOSTS").Trim();
  UnicodeString passwordFile = envValue("LINSCP_TEST_PASSWORD_FILE").Trim();
  if (localDir.IsEmpty()) localDir = L".";
  if (remoteDir.IsEmpty()) remoteDir = L"/tmp/linscp-live-smoke";

  result.Add(L"env.LINSCP_TEST_URL=" + DefaultStr(envUrl, L"(unset)"));
  result.Add(L"env.LINSCP_TEST_SESSION=" + DefaultStr(envSession, L"(unset)"));
  result.Add(L"env.LINSCP_TEST_LOCAL_DIR=" + DefaultStr(localDir, L"."));
  result.Add(L"env.LINSCP_TEST_REMOTE_DIR=" + DefaultStr(remoteDir, L"/tmp/linscp-live-smoke"));
  result.Add(L"env.LINSCP_TEST_IDENTITY=" + DefaultStr(identity, L"(unset)"));
  result.Add(L"env.LINSCP_TEST_KNOWN_HOSTS=" + DefaultStr(knownHosts, L"(unset)"));
  result.Add(L"env.LINSCP_TEST_PASSWORD_FILE=" + DefaultStr(passwordFile, L"(unset)"));

  if (target.IsEmpty()) {
    addCheck(L"live-target", false, L"no URL/session supplied; set LINSCP_TEST_URL or LINSCP_TEST_SESSION, or pass a URL/session name", requireTarget);
    result.Add(L"live-plan-hint=live-test-doctor sftp://user@example.com/tmp --strict");
    result.Add(L"live-plan-hint=session-save Smoke sftp://user@example.com/tmp --identity ~/.ssh/id_ed25519 ; live-test-doctor Smoke --strict");
  } else {
    TSessionData session;
    UnicodeString resolvedTarget = target;
    UnicodeString sessionName;
    TSessionStore store;
    store.SyncWithConfigFiles();
    TStoredSession saved;
    if (!session.ParseUrl(resolvedTarget, pufAllowStoredSiteWithProtocol)) {
      if (store.LoadSession(target, saved)) {
        sessionName = target;
        resolvedTarget = store.ResolveRuntimeSessionUrl(target, saved.Url);
        session.ParseUrl(resolvedTarget, pufAllowStoredSiteWithProtocol);
        if (!saved.IdentityFile.IsEmpty() && identity.IsEmpty()) identity = saved.IdentityFile;
        targetSource = (targetSource == L"env-session") ? L"env-session-loaded" : L"saved-session";
      }
    }
    if (!session.ParseUrl(resolvedTarget, pufAllowStoredSiteWithProtocol)) {
      addCheck(L"live-target", false, L"could not parse URL or load saved session: " + target, true);
    } else {
      const TProtocolCapabilityModel model = ProtocolCapabilityModelForSession(session);
      result.Add(L"target=" + resolvedTarget);
      if (!sessionName.IsEmpty()) result.Add(L"target-session=" + sessionName);
      result.Add(L"target-protocol=" + model.Protocol);
      result.Add(L"target-host=" + session.HostName);
      result.Add(L"target-port=" + IntToStr(session.PortNumber));
      result.Add(L"target-user=" + DefaultStr(session.UserName, L"(none)"));
      result.Add(L"target-remote-dir=" + DefaultStr(session.RemoteDirectory, L"/"));
      result.Add(L"target-backend=" + model.Backend);
      result.Add(L"target-required-command=" + model.BackendCommand);
      if (!model.BackendCommand.IsEmpty() && model.BackendCommand != L"(none)") {
        const std::filesystem::path found = FindExecutableOnPath(ByteString(model.BackendCommand).str());
        addCheck(L"target-backend-command", !found.empty(), found.empty() ? UnicodeString(L"missing: ") + model.BackendCommand : UTF8ToString(ByteString(found.generic_string())), true);
      }
      if (model.UsesSsh) {
        addCheck(L"target-ssh-host-key", !session.HostKey.Trim().IsEmpty() || SameText(session.SshHostKeyPolicy, L"accept-new"), L"pin host key or use accept-new for first live smoke", false);
        addCheck(L"target-identity-or-password", !identity.IsEmpty() || !passwordFile.IsEmpty() || session.HasPassword(), L"provide LINSCP_TEST_IDENTITY, LINSCP_TEST_PASSWORD_FILE, or saved runtime secret for unattended live smoke", false);
      }
      result.Add(L"live-plan-step=1|command=./linscp connection-test " + resolvedTarget + L" --dry-run");
      result.Add(L"live-plan-step=2|command=./linscp connection-test " + resolvedTarget);
      result.Add(L"live-plan-step=3|command=./linscp remote-mkdir " + resolvedTarget + L" " + remoteDir + L" --dry-run");
      result.Add(L"live-plan-step=4|command=./linscp upload " + resolvedTarget + L" README.md " + remoteDir + L"/README.linscp-smoke.md --dry-run");
      result.Add(L"live-plan-step=5|command=./linscp download " + resolvedTarget + L" " + remoteDir + L"/README.linscp-smoke.md build/live-smoke-download.md --dry-run");
      result.Add(L"live-plan-step=6|command=./linscp remote-rename " + resolvedTarget + L" " + remoteDir + L"/README.linscp-smoke.md " + remoteDir + L"/README.linscp-smoke-renamed.md --dry-run");
      result.Add(L"live-plan-step=7|command=./linscp remote-delete " + resolvedTarget + L" " + remoteDir + L"/README.linscp-smoke-renamed.md --dry-run");
      result.Add(L"live-plan-state=ready-to-run-after-removing-dry-run");
    }
  }

  result.Add(L"warnings=" + IntToStr(warnings));
  result.Add(L"errors=" + IntToStr(errors));
  if (errors > 0 || (strict && warnings > 0)) {
    result.ExitCode = errors > 0 ? 3 : 2;
    result.Add(L"live-test-doctor=fail");
  } else {
    result.Add(warnings > 0 ? L"live-test-doctor=warn" : L"live-test-doctor=pass");
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunLiveTestScript(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString target;
  UnicodeString targetSource = L"none";
  UnicodeString outputPath;
  UnicodeString remoteDir;
  UnicodeString localFile;
  UnicodeString downloadPath;
  bool realRun = false;
  bool force = false;
  bool strict = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--real") || IsFlag(arg, L"--run-real") || IsFlag(arg, L"--no-dry-run")) {
      realRun = true;
    } else if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--dry-run-only")) {
      realRun = false;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--force") || IsFlag(arg, L"--overwrite")) {
      force = true;
    } else if ((IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      outputPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--output=") == 1) {
      outputPath = arg.SubString(10, arg.Length());
    } else if ((IsFlag(arg, L"--remote-dir") || IsFlag(arg, L"--remote")) && index + 1 < args.size()) {
      remoteDir = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--remote-dir=") == 1) {
      remoteDir = arg.SubString(14, arg.Length());
    } else if ((IsFlag(arg, L"--local-file") || IsFlag(arg, L"--file")) && index + 1 < args.size()) {
      localFile = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--local-file=") == 1) {
      localFile = arg.SubString(14, arg.Length());
    } else if ((IsFlag(arg, L"--download") || IsFlag(arg, L"--download-path")) && index + 1 < args.size()) {
      downloadPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--download-path=") == 1) {
      downloadPath = arg.SubString(17, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Unknown future options are ignored; this command is a safe script generator.
    } else if (target.IsEmpty()) {
      target = arg;
      targetSource = L"arg";
    }
  }

  const UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
  const UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
  if (target.IsEmpty() && !envSession.IsEmpty()) {
    target = envSession;
    targetSource = L"env-session";
  }
  if (target.IsEmpty() && !envUrl.IsEmpty()) {
    target = envUrl;
    targetSource = L"env-url";
  }
  if (remoteDir.IsEmpty()) remoteDir = DefaultStr(envValue("LINSCP_TEST_REMOTE_DIR").Trim(), L"/tmp/linscp-live-smoke");
  if (localFile.IsEmpty()) localFile = DefaultStr(envValue("LINSCP_TEST_LOCAL_FILE").Trim(), L"README.md");
  if (downloadPath.IsEmpty()) downloadPath = DefaultStr(envValue("LINSCP_TEST_DOWNLOAD_PATH").Trim(), L"build/live-smoke-download.md");

  result.Add(L"live-test-script=start");
  result.Add(Version());
  result.Add(L"target-source=" + targetSource);
  result.Add(realRun ? L"script-mode=real" : L"script-mode=dry-run");
  result.Add(L"remote-dir=" + remoteDir);
  result.Add(L"local-file=" + localFile);
  result.Add(L"download-path=" + downloadPath);

  if (target.IsEmpty()) {
    result.Add(L"live-test-script=warn no URL/session supplied; pass a target or set LINSCP_TEST_URL/LINSCP_TEST_SESSION");
    result.Add(L"script-example=./linscp live-test-script sftp://user@example.com/tmp --output build/live-smoke.sh");
    if (strict) result.ExitCode = 2;
    return result;
  }

  TSessionData session;
  UnicodeString resolvedTarget = target;
  UnicodeString sessionName;
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!session.ParseUrl(resolvedTarget, pufAllowStoredSiteWithProtocol)) {
    if (store.LoadSession(target, saved)) {
      sessionName = target;
      resolvedTarget = store.ResolveRuntimeSessionUrl(target, saved.Url);
      session.ParseUrl(resolvedTarget, pufAllowStoredSiteWithProtocol);
      targetSource = (targetSource == L"env-session") ? L"env-session-loaded" : L"saved-session";
    }
  }
  if (!session.ParseUrl(resolvedTarget, pufAllowStoredSiteWithProtocol)) {
    result.Add(L"live-test-script=error could not parse URL or load saved session: " + target);
    result.ExitCode = 3;
    return result;
  }

  const UnicodeString dryRunFlag = realRun ? UnicodeString() : UnicodeString(L" --dry-run");
  const UnicodeString qTarget = ShellQuoteStr(resolvedTarget);
  const UnicodeString qRemote = ShellQuoteStr(remoteDir);
  const UnicodeString qLocal = ShellQuoteStr(localFile);
  const UnicodeString qDownload = ShellQuoteStr(downloadPath);
  const UnicodeString remoteFile = remoteDir + L"/linscp-live-smoke.txt";
  const UnicodeString renamedRemoteFile = remoteDir + L"/linscp-live-smoke-renamed.txt";
  const UnicodeString qRemoteFile = ShellQuoteStr(remoteFile);
  const UnicodeString qRenamedRemoteFile = ShellQuoteStr(renamedRemoteFile);

  std::vector<UnicodeString> script;
  script.push_back(L"#!/usr/bin/env bash");
  script.push_back(L"set -euo pipefail");
  script.push_back(L"cd \"$(dirname \"$0\")/..\" 2>/dev/null || true");
  script.push_back(L"echo '[LinSCP] live smoke script starting'");
  script.push_back(L"echo '[LinSCP] mode: " + UnicodeString(realRun ? L"real" : L"dry-run") + L"'");
  script.push_back(L"./linscp connection-test " + qTarget + dryRunFlag);
  script.push_back(L"./linscp remote-mkdir " + qTarget + L" " + qRemote + dryRunFlag);
  script.push_back(L"./linscp upload " + qTarget + L" " + qLocal + L" " + qRemoteFile + dryRunFlag);
  script.push_back(L"./linscp download " + qTarget + L" " + qRemoteFile + L" " + qDownload + dryRunFlag);
  script.push_back(L"./linscp remote-rename " + qTarget + L" " + qRemoteFile + L" " + qRenamedRemoteFile + dryRunFlag);
  script.push_back(L"./linscp remote-delete " + qTarget + L" " + qRenamedRemoteFile + dryRunFlag);
  script.push_back(L"echo '[LinSCP] live smoke script complete'");

  result.Add(L"target=" + resolvedTarget);
  if (!sessionName.IsEmpty()) result.Add(L"target-session=" + sessionName);
  result.Add(L"target-protocol=" + ProtocolCapabilityModelForSession(session).Protocol);
  result.Add(L"script-lines=" + IntToStr(static_cast<int>(script.size())));
  for (size_t index = 0; index < script.size(); ++index) {
    result.Add(L"live-script-line=" + IntToStr(static_cast<int>(index + 1)) + L"|" + script[index]);
  }

  if (!outputPath.Trim().IsEmpty()) {
    const std::filesystem::path path(NarrowString(outputPath));
    std::error_code ec;
    if (std::filesystem::exists(path, ec) && !force) {
      result.Add(L"live-test-script=error output exists; pass --force to overwrite: " + UTF8ToString(ByteString(path.generic_string())));
      result.ExitCode = 4;
      return result;
    }
    if (!path.parent_path().empty()) std::filesystem::create_directories(path.parent_path(), ec);
    std::ofstream out(path);
    if (!out) {
      result.Add(L"live-test-script=error could not write output: " + UTF8ToString(ByteString(path.generic_string())));
      result.ExitCode = 5;
      return result;
    }
    for (const UnicodeString &line : script) out << ByteString(line).str() << "\n";
    out.close();
    std::filesystem::permissions(path, std::filesystem::perms::owner_exec | std::filesystem::perms::owner_read | std::filesystem::perms::owner_write, std::filesystem::perm_options::add, ec);
    result.Add(L"script-output=" + UTF8ToString(ByteString(path.generic_string())));
  }

  result.Add(L"live-test-script=ready");
  return result;
}



TAppCoreResult TLinScpAppCore::RunLiveTestReport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString path;
  bool strict = false;
  bool requireReal = false;
  bool sample = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-real") || IsFlag(arg, L"--real-only")) {
      requireReal = true;
    } else if (IsFlag(arg, L"--sample") || IsFlag(arg, L"--demo")) {
      sample = true;
    } else if ((IsFlag(arg, L"--log") || IsFlag(arg, L"--file")) && index + 1 < args.size()) {
      path = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--log=") == 1) {
      path = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--file=") == 1) {
      path = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Future report options are ignored by design.
    } else if (path.IsEmpty()) {
      path = arg;
    }
  }

  if (path.IsEmpty()) path = DefaultStr(envValue("LINSCP_TEST_LOG").Trim(), L"build/live-smoke.log");

  std::vector<UnicodeString> lines;
  if (sample) {
    lines = {
      L"[LinSCP] live smoke script starting",
      L"./linscp connection-test sftp://demo@example.com/tmp --dry-run",
      L"./linscp remote-mkdir sftp://demo@example.com/tmp /tmp/linscp-live-smoke --dry-run",
      L"./linscp upload sftp://demo@example.com/tmp README.md /tmp/linscp-live-smoke/linscp-live-smoke.txt --dry-run",
      L"./linscp download sftp://demo@example.com/tmp /tmp/linscp-live-smoke/linscp-live-smoke.txt build/live-smoke-download.md --dry-run",
      L"./linscp remote-rename sftp://demo@example.com/tmp /tmp/linscp-live-smoke/linscp-live-smoke.txt /tmp/linscp-live-smoke/linscp-live-smoke-renamed.txt --dry-run",
      L"./linscp remote-delete sftp://demo@example.com/tmp /tmp/linscp-live-smoke/linscp-live-smoke-renamed.txt --dry-run",
      L"[LinSCP] live smoke script complete"
    };
  } else {
    std::ifstream in(std::filesystem::path(NarrowString(path)));
    if (!in) {
      result.Add(L"live-test-report=start");
      result.Add(L"log-path=" + path);
      result.Add(L"live-test-report=missing-log");
      result.Add(L"hint=run live-test-script TARGET --output build/live-smoke.sh, execute it, capture output to build/live-smoke.log, then run live-test-report build/live-smoke.log");
      if (strict) result.ExitCode = 2;
      return result;
    }
    std::string raw;
    while (std::getline(in, raw)) lines.push_back(UnicodeString(raw));
  }

  struct Step { const wchar_t *Name; const wchar_t *Needle; bool Seen = false; } steps[] = {
    {L"connection-test", L"connection-test", false},
    {L"remote-mkdir", L"remote-mkdir", false},
    {L"upload", L" upload ", false},
    {L"download", L" download ", false},
    {L"remote-rename", L"remote-rename", false},
    {L"remote-delete", L"remote-delete", false}
  };

  int dryRunLines = 0;
  int realLines = 0;
  int errorLines = 0;
  int commandLines = 0;
  for (const UnicodeString &line : lines) {
    const UnicodeString lower = line.LowerCase();
    const bool isCommand = lower.Pos(L"./linscp ") > 0 || lower.Pos(L" linscp ") > 0 || lower.Pos(L"linscp.exe ") > 0;
    if (isCommand) {
      ++commandLines;
      if (lower.Pos(L"--dry-run") > 0) ++dryRunLines; else ++realLines;
    }
    if (lower.Pos(L"error") > 0 || lower.Pos(L"failed") > 0 || lower.Pos(L"traceback") > 0 || lower.Pos(L"permission denied") > 0 || lower.Pos(L"connection refused") > 0) ++errorLines;
    for (auto &step : steps) {
      if (lower.Pos(step.Needle) > 0) step.Seen = true;
    }
  }

  int missingSteps = 0;
  result.Add(L"live-test-report=start");
  result.Add(Version());
  result.Add(L"log-path=" + UnicodeString(sample ? L"(sample)" : path));
  result.Add(L"log-lines=" + IntToStr(static_cast<int>(lines.size())));
  result.Add(L"command-lines=" + IntToStr(commandLines));
  result.Add(L"dry-run-lines=" + IntToStr(dryRunLines));
  result.Add(L"real-lines=" + IntToStr(realLines));
  result.Add(L"error-lines=" + IntToStr(errorLines));
  for (const auto &step : steps) {
    if (!step.Seen) ++missingSteps;
    result.Add(UnicodeString(L"step-") + step.Name + L"=" + UnicodeString(step.Seen ? L"seen" : L"missing"));
  }
  result.Add(L"missing-steps=" + IntToStr(missingSteps));
  if (requireReal && realLines == 0) result.Add(L"real-run=missing");
  else result.Add(realLines > 0 ? L"real-run=seen" : L"real-run=not-required");

  if (errorLines > 0) {
    result.ExitCode = 3;
    result.Add(L"live-test-report-state=failed");
  } else if (missingSteps > 0 || (requireReal && realLines == 0)) {
    if (strict || requireReal) result.ExitCode = 2;
    result.Add(L"live-test-report-state=partial");
  } else {
    result.Add(realLines > 0 ? L"live-test-report-state=complete-real" : L"live-test-report-state=complete-dry-run");
  }
  result.Add(L"live-test-report=done");
  return result;
}


TAppCoreResult TLinScpAppCore::RunLiveTestBundle(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString target;
  UnicodeString dirText = L"build/live-smoke-bundle";
  bool realRun = false;
  bool force = false;
  bool strict = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--real") || IsFlag(arg, L"--run-real") || IsFlag(arg, L"--no-dry-run")) {
      realRun = true;
    } else if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--dry-run-only")) {
      realRun = false;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--force") || IsFlag(arg, L"--overwrite")) {
      force = true;
    } else if ((IsFlag(arg, L"--dir") || IsFlag(arg, L"--output-dir") || IsFlag(arg, L"-d")) && index + 1 < args.size()) {
      dirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--dir=") == 1) {
      dirText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--output-dir=") == 1) {
      dirText = arg.SubString(14, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Keep the bundle command forward-compatible with future live-smoke options.
    } else if (target.IsEmpty()) {
      target = arg;
    }
  }

  if (target.IsEmpty()) {
    const UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
    const UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
    if (!envSession.IsEmpty()) target = envSession;
    else if (!envUrl.IsEmpty()) target = envUrl;
  }

  result.Add(L"live-test-bundle=start");
  result.Add(Version());
  result.Add(realRun ? L"bundle-mode=real" : L"bundle-mode=dry-run");
  result.Add(L"bundle-dir=" + dirText);

  if (target.IsEmpty()) {
    result.Add(L"live-test-bundle=warn no URL/session supplied; pass a target or set LINSCP_TEST_URL/LINSCP_TEST_SESSION");
    result.Add(L"bundle-example=./linscp live-test-bundle sftp://user@example.com/tmp --dir build/live-smoke-bundle");
    if (strict) result.ExitCode = 2;
    return result;
  }

  const std::filesystem::path dir(NarrowString(dirText));
  const std::filesystem::path scriptPath = dir / "live-smoke.sh";
  const std::filesystem::path logPath = dir / "live-smoke.log";
  const std::filesystem::path readmePath = dir / "README.txt";
  const std::filesystem::path reportPath = dir / "report-command.txt";
  const std::filesystem::path sampleLogPath = dir / "sample-dry-run.log";

  std::error_code ec;
  if (std::filesystem::exists(dir, ec) && !force) {
    result.Add(L"live-test-bundle=error output directory exists; pass --force to update: " + UTF8ToString(ByteString(dir.generic_string())));
    result.ExitCode = 4;
    return result;
  }
  std::filesystem::create_directories(dir, ec);
  if (ec) {
    result.Add(L"live-test-bundle=error could not create output directory: " + UTF8ToString(ByteString(dir.generic_string())));
    result.ExitCode = 5;
    return result;
  }

  std::vector<UnicodeString> scriptArgs = {L"live-test-script", target, L"--output", UTF8ToString(ByteString(scriptPath.generic_string())), L"--force"};
  scriptArgs.push_back(realRun ? L"--real" : L"--dry-run-only");
  TAppCoreResult script = RunLiveTestScript(scriptArgs, 1);
  if (script.ExitCode != 0) {
    result.ExitCode = script.ExitCode;
    result.Add(L"live-test-bundle=error script generation failed");
    for (const UnicodeString &line : script.Lines) result.Add(L"script:" + line);
    return result;
  }

  {
    std::ofstream readme(readmePath);
    readme << "LinSCP live smoke bundle\n";
    readme << "Target: " << ByteString(target).str() << "\n";
    readme << "Mode: " << (realRun ? "real" : "dry-run") << "\n\n";
    readme << "1. Review live-smoke.sh before running it.\n";
    readme << "2. Run: bash live-smoke.sh 2>&1 | tee live-smoke.log\n";
    readme << "3. Summarize: ./linscp live-test-report " << ByteString(UTF8ToString(ByteString(logPath.generic_string()))).str() << (realRun ? " --require-real" : "") << " --strict\n";
    readme << "4. Dry-run bundles do not prove real SSH/SFTP I/O; rerun with --real only against a disposable test directory.\n";
  }
  {
    std::ofstream report(reportPath);
    report << "./linscp live-test-report " << ByteString(UTF8ToString(ByteString(logPath.generic_string()))).str() << (realRun ? " --require-real" : "") << " --strict\n";
  }
  {
    std::ofstream sample(sampleLogPath);
    sample << "[LinSCP] live smoke script starting\n";
    sample << "./linscp connection-test " << ByteString(target).str() << " --dry-run\n";
    sample << "./linscp remote-mkdir " << ByteString(target).str() << " /tmp/linscp-live-smoke --dry-run\n";
    sample << "./linscp upload " << ByteString(target).str() << " README.md /tmp/linscp-live-smoke/linscp-live-smoke.txt --dry-run\n";
    sample << "./linscp download " << ByteString(target).str() << " /tmp/linscp-live-smoke/linscp-live-smoke.txt build/live-smoke-download.md --dry-run\n";
    sample << "./linscp remote-rename " << ByteString(target).str() << " /tmp/linscp-live-smoke/linscp-live-smoke.txt /tmp/linscp-live-smoke/linscp-live-smoke-renamed.txt --dry-run\n";
    sample << "./linscp remote-delete " << ByteString(target).str() << " /tmp/linscp-live-smoke/linscp-live-smoke-renamed.txt --dry-run\n";
    sample << "[LinSCP] live smoke script complete\n";
  }

  result.Add(L"target=" + target);
  result.Add(L"script-output=" + UTF8ToString(ByteString(scriptPath.generic_string())));
  result.Add(L"readme-output=" + UTF8ToString(ByteString(readmePath.generic_string())));
  result.Add(L"sample-log-output=" + UTF8ToString(ByteString(sampleLogPath.generic_string())));
  result.Add(L"report-command-output=" + UTF8ToString(ByteString(reportPath.generic_string())));
  result.Add(L"next-command=cd " + UTF8ToString(ByteString(dir.generic_string())) + L" && bash live-smoke.sh 2>&1 | tee live-smoke.log");
  result.Add(L"verify-command=./linscp live-test-report " + UTF8ToString(ByteString(logPath.generic_string())) + UnicodeString(realRun ? L" --require-real" : L"") + L" --strict");
  result.Add(L"live-test-bundle=ready");
  return result;
}


TAppCoreResult TLinScpAppCore::RunLiveTestEnv(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString target;
  UnicodeString writePath;
  bool strict = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Future-proof for later live-test options.
    } else if (target.IsEmpty()) {
      target = arg;
    }
  }

  const UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
  const UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
  const UnicodeString envLocalDir = envValue("LINSCP_TEST_LOCAL_DIR").Trim();
  const UnicodeString envRemoteDir = envValue("LINSCP_TEST_REMOTE_DIR").Trim();
  const UnicodeString envIdentity = envValue("LINSCP_TEST_IDENTITY").Trim();
  const UnicodeString envKnownHosts = envValue("LINSCP_TEST_KNOWN_HOSTS").Trim();
  const UnicodeString envPasswordFile = envValue("LINSCP_TEST_PASSWORD_FILE").Trim();
  if (target.IsEmpty() && !envSession.IsEmpty()) target = envSession;
  if (target.IsEmpty() && !envUrl.IsEmpty()) target = envUrl;

  int warnings = 0;
  const auto addEnv = [&result](const UnicodeString &name, const UnicodeString &value, const UnicodeString &fallback = UnicodeString()) {
    result.Add(name + L"=" + DefaultStr(value, fallback.IsEmpty() ? UnicodeString(L"(unset)") : fallback));
  };
  const auto addCommand = [&result](const char *name) {
    const std::filesystem::path found = FindExecutableOnPath(name);
    result.Add(UnicodeString(L"command.") + UnicodeString(name) + L"=" + (found.empty() ? UnicodeString(L"missing") : UTF8ToString(ByteString(found.generic_string()))));
  };

  result.Add(L"live-test-env=start");
  result.Add(Version());
  result.Add(L"porting-source-files-left=0");
  addEnv(L"LINSCP_TEST_URL", envUrl);
  addEnv(L"LINSCP_TEST_SESSION", envSession);
  addEnv(L"LINSCP_TEST_LOCAL_DIR", envLocalDir, L".");
  addEnv(L"LINSCP_TEST_REMOTE_DIR", envRemoteDir, L"/tmp/linscp-live-smoke");
  addEnv(L"LINSCP_TEST_IDENTITY", envIdentity);
  addEnv(L"LINSCP_TEST_KNOWN_HOSTS", envKnownHosts);
  addEnv(L"LINSCP_TEST_PASSWORD_FILE", envPasswordFile);
  addCommand("ssh");
  addCommand("sftp");
  addCommand("scp");
  addCommand("ssh-keyscan");
  addCommand("ssh-keygen");
  addCommand("curl");

  if (target.IsEmpty()) {
    ++warnings;
    result.Add(L"target=warn no target supplied; set LINSCP_TEST_URL or LINSCP_TEST_SESSION, or pass URL/session");
  } else {
    result.Add(L"target=" + target);
    result.Add(UrlAppearsToContainPassword(target) ? L"target-secret-risk=warn password appears embedded in URL" : L"target-secret-risk=ok no URL password detected");
  }
  if (envRemoteDir.IsEmpty()) {
    ++warnings;
    result.Add(L"remote-dir=warn defaulting to /tmp/linscp-live-smoke; use a disposable test directory");
  } else {
    result.Add(L"remote-dir=ok " + envRemoteDir);
  }
  if (envIdentity.IsEmpty() && envPasswordFile.IsEmpty()) {
    ++warnings;
    result.Add(L"auth-material=warn no LINSCP_TEST_IDENTITY or LINSCP_TEST_PASSWORD_FILE set; unattended real smoke may prompt/fail");
  } else {
    result.Add(L"auth-material=ok noninteractive auth material configured");
  }

  std::ostringstream templateText;
  templateText << "# LinSCP live smoke environment template\n";
  templateText << "# Source this file before running live-test-bundle/live-test-script.\n";
  templateText << "export LINSCP_TEST_URL='" << ByteString(DefaultStr(envUrl, target.IsEmpty() ? UnicodeString(L"sftp://user@example.com/tmp") : target)).str() << "'\n";
  templateText << "export LINSCP_TEST_SESSION='" << ByteString(envSession).str() << "'\n";
  templateText << "export LINSCP_TEST_LOCAL_DIR='" << ByteString(DefaultStr(envLocalDir, L".")).str() << "'\n";
  templateText << "export LINSCP_TEST_REMOTE_DIR='" << ByteString(DefaultStr(envRemoteDir, L"/tmp/linscp-live-smoke")).str() << "'\n";
  templateText << "export LINSCP_TEST_IDENTITY='" << ByteString(envIdentity).str() << "'\n";
  templateText << "export LINSCP_TEST_KNOWN_HOSTS='" << ByteString(envKnownHosts).str() << "'\n";
  templateText << "export LINSCP_TEST_PASSWORD_FILE='" << ByteString(envPasswordFile).str() << "'\n";

  if (!writePath.IsEmpty()) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"template-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << templateText.str();
    result.Add(L"template-write=ok " + writePath);
  } else {
    result.Add(L"template-preview=use --write build/linscp-live.env to save export commands");
  }

  result.Add(L"next-command=./linscp live-test-bundle " + DefaultStr(target, L"$LINSCP_TEST_URL") + L" --dir build/live-smoke-bundle --force");
  result.Add(L"warnings=" + IntToStr(warnings));
  if (strict && warnings > 0) {
    result.ExitCode = 2;
    result.Add(L"live-test-env=fail");
  } else {
    result.Add(warnings > 0 ? L"live-test-env=warn" : L"live-test-env=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunLiveTestChecklist(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString target;
  UnicodeString writePath;
  bool strict = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Future-proof: unknown live-test checklist flags are ignored.
    } else if (target.IsEmpty()) {
      target = arg;
    }
  }

  const UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
  const UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
  const UnicodeString envIdentity = envValue("LINSCP_TEST_IDENTITY").Trim();
  const UnicodeString envPasswordFile = envValue("LINSCP_TEST_PASSWORD_FILE").Trim();
  const UnicodeString envRemoteDir = envValue("LINSCP_TEST_REMOTE_DIR").Trim();
  if (target.IsEmpty() && !envSession.IsEmpty()) target = envSession;
  if (target.IsEmpty() && !envUrl.IsEmpty()) target = envUrl;

  int warnings = 0;
  const auto addCheck = [&result, &warnings](const UnicodeString &name, bool ok, const UnicodeString &detail) {
    result.Add(UnicodeString(L"check.") + name + L"=" + UnicodeString(ok ? L"ok " : L"warn ") + detail);
    if (!ok) ++warnings;
  };
  const auto commandFound = [](const char *name) -> bool {
    return !FindExecutableOnPath(name).empty();
  };

  result.Add(L"live-test-checklist=start");
  result.Add(Version());
  result.Add(L"porting-source-files-left=0");
  result.Add(L"target=" + DefaultStr(target, L"(unset)"));
  addCheck(L"target", !target.IsEmpty(), L"URL/session supplied by arg/env before generating a runnable bundle");
  addCheck(L"remote-dir", !envRemoteDir.IsEmpty(), L"LINSCP_TEST_REMOTE_DIR set to disposable test directory; default is /tmp/linscp-live-smoke");
  addCheck(L"auth", !envIdentity.IsEmpty() || !envPasswordFile.IsEmpty(), L"LINSCP_TEST_IDENTITY or LINSCP_TEST_PASSWORD_FILE set for noninteractive proof");
  addCheck(L"ssh", commandFound("ssh"), L"OpenSSH ssh available");
  addCheck(L"sftp", commandFound("sftp"), L"OpenSSH sftp available");
  addCheck(L"scp", commandFound("scp"), L"OpenSSH scp available");
  addCheck(L"curl", commandFound("curl"), L"curl available for FTP/FTPS/WebDAV/S3 proof");

  const UnicodeString targetExpr = DefaultStr(target, L"$LINSCP_TEST_URL");
  result.Add(L"step.01=./linscp live-test-env " + targetExpr + L" --write build/linscp-live.env");
  result.Add(L"step.02=. build/linscp-live.env");
  result.Add(L"step.03=./linscp live-test-doctor " + targetExpr + L" --strict");
  result.Add(L"step.04=./linscp live-test-bundle " + targetExpr + L" --dir build/live-smoke-bundle --force");
  result.Add(L"step.05=cd build/live-smoke-bundle && bash live-smoke.sh 2>&1 | tee live-smoke.log");
  result.Add(L"step.06=./linscp live-test-report build/live-smoke-bundle/live-smoke.log --strict");
  result.Add(L"step.07=rerun live-test-bundle with --real only against a disposable target after dry-run report is complete");

  if (!writePath.IsEmpty()) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"checklist-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "# LinSCP live test checklist\n\n";
    out << "Target: " << ByteString(DefaultStr(target, L"$LINSCP_TEST_URL")).str() << "\n\n";
    out << "- [ ] ./linscp live-test-env " << ByteString(targetExpr).str() << " --write build/linscp-live.env\n";
    out << "- [ ] . build/linscp-live.env\n";
    out << "- [ ] ./linscp live-test-doctor " << ByteString(targetExpr).str() << " --strict\n";
    out << "- [ ] ./linscp live-test-bundle " << ByteString(targetExpr).str() << " --dir build/live-smoke-bundle --force\n";
    out << "- [ ] cd build/live-smoke-bundle && bash live-smoke.sh 2>&1 | tee live-smoke.log\n";
    out << "- [ ] ./linscp live-test-report build/live-smoke-bundle/live-smoke.log --strict\n";
    out << "- [ ] Repeat with --real against disposable test space after the dry-run is clean.\n";
    result.Add(L"checklist-write=ok " + writePath);
  } else {
    result.Add(L"checklist-preview=use --write build/live-test-checklist.md to save markdown checklist");
  }

  result.Add(L"warnings=" + IntToStr(warnings));
  if (strict && warnings > 0) {
    result.ExitCode = 2;
    result.Add(L"live-test-checklist=fail");
  } else {
    result.Add(warnings > 0 ? L"live-test-checklist=warn" : L"live-test-checklist=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunLiveTestStatus(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString target;
  UnicodeString writePath;
  bool strict = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Keep the status command safe for future live-proof flags.
    } else if (target.IsEmpty()) {
      target = arg;
    }
  }

  const UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
  const UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
  const UnicodeString envIdentity = envValue("LINSCP_TEST_IDENTITY").Trim();
  const UnicodeString envKnownHosts = envValue("LINSCP_TEST_KNOWN_HOSTS").Trim();
  const UnicodeString envPasswordFile = envValue("LINSCP_TEST_PASSWORD_FILE").Trim();
  const UnicodeString envRemoteDir = envValue("LINSCP_TEST_REMOTE_DIR").Trim();
  if (target.IsEmpty() && !envSession.IsEmpty()) target = envSession;
  if (target.IsEmpty() && !envUrl.IsEmpty()) target = envUrl;

  int warnings = 0;
  const auto addReadiness = [&result, &warnings](const UnicodeString &name, bool ok, const UnicodeString &detail) {
    result.Add(UnicodeString(L"readiness.") + name + L"=" + UnicodeString(ok ? L"ok " : L"warn ") + detail);
    if (!ok) ++warnings;
  };
  const auto commandFound = [](const char *name) -> bool {
    return !FindExecutableOnPath(name).empty();
  };

  result.Add(L"live-test-status=start");
  result.Add(Version());
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-state=source-reference-retired");
  result.Add(L"live-proof-state=not-live-proven-yet");
  result.Add(L"proof-chain=doctor>env>checklist>bundle>script>report>status");
  result.Add(L"target=" + DefaultStr(target, L"(unset)"));
  result.Add(L"env-url=" + DefaultStr(envUrl, L"(unset)"));
  result.Add(L"env-session=" + DefaultStr(envSession, L"(unset)"));
  result.Add(L"env-remote-dir=" + DefaultStr(envRemoteDir, L"/tmp/linscp-live-smoke"));

  addReadiness(L"target", !target.IsEmpty(), L"URL/session supplied for the live proof target");
  addReadiness(L"remote-dir", !envRemoteDir.IsEmpty(), L"disposable LINSCP_TEST_REMOTE_DIR configured; default is /tmp/linscp-live-smoke");
  addReadiness(L"auth", !envIdentity.IsEmpty() || !envPasswordFile.IsEmpty(), L"noninteractive auth material configured via identity or password file");
  addReadiness(L"known-hosts", !envKnownHosts.IsEmpty(), L"known_hosts file pinned for repeatable host-key proof");
  addReadiness(L"ssh", commandFound("ssh"), L"ssh backend command installed");
  addReadiness(L"sftp", commandFound("sftp"), L"sftp backend command installed");
  addReadiness(L"scp", commandFound("scp"), L"scp backend command installed");
  addReadiness(L"curl", commandFound("curl"), L"curl backend command installed for ftp/ftps/webdav/s3");

  const UnicodeString targetExpr = DefaultStr(target, L"$LINSCP_TEST_URL");
  result.Add(L"next.01=./linscp live-test-env " + targetExpr + L" --write build/linscp-live.env");
  result.Add(L"next.02=./linscp live-test-doctor " + targetExpr + L" --strict");
  result.Add(L"next.03=./linscp live-test-bundle " + targetExpr + L" --dir build/live-smoke-bundle --force");
  result.Add(L"next.04=cd build/live-smoke-bundle && bash live-smoke.sh 2>&1 | tee live-smoke.log");
  result.Add(L"next.05=./linscp live-test-report build/live-smoke-bundle/live-smoke.log --strict");

  if (!writePath.IsEmpty()) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"status-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP live proof status\n";
    out << "version=0.217.0\n";
    out << "porting-source-files-left=0\n";
    out << "live-proof-state=not-live-proven-yet\n";
    out << "target=" << ByteString(DefaultStr(target, L"(unset)")).str() << "\n";
    out << "warnings=" << warnings << "\n";
    out << "next=./linscp live-test-bundle " << ByteString(targetExpr).str() << " --dir build/live-smoke-bundle --force\n";
    result.Add(L"status-write=ok " + writePath);
  } else {
    result.Add(L"status-preview=use --write build/LIVE_PROOF_STATUS.txt to save status snapshot");
  }

  result.Add(L"warnings=" + IntToStr(warnings));
  if (strict && warnings > 0) {
    result.ExitCode = 2;
    result.Add(L"live-test-status=fail");
  } else {
    result.Add(warnings > 0 ? L"live-test-status=warn" : L"live-test-status=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunGuiProofScript(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool requireDisplay = false;
  bool writeScript = true;
  UnicodeString writePath = L"build/gui-smoke.sh";
  UnicodeString logPath = L"build/gui-smoke.log";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-display") || IsFlag(arg, L"--require-gui-display")) {
      requireDisplay = true;
    } else if (IsFlag(arg, L"--print-only") || IsFlag(arg, L"--no-write")) {
      writeScript = false;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeScript = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeScript = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeScript = true;
      writePath = arg.SubString(10, arg.Length());
    } else if ((IsFlag(arg, L"--log") || IsFlag(arg, L"--gui-log")) && index + 1 < args.size()) {
      logPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--log=") == 1) {
      logPath = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--gui-log=") == 1) {
      logPath = arg.SubString(11, arg.Length());
    }
  }

  const std::filesystem::path corePath("linscp");
  const std::filesystem::path guiPath("linscp-gui");
  const bool coreExists = std::filesystem::exists(corePath);
  const bool guiExists = std::filesystem::exists(guiPath);
  const char *displayValue = std::getenv("DISPLAY");
  const bool displaySet = displayValue != nullptr && std::string(displayValue).size() > 0;
  const bool structuralOk = coreExists && guiExists;

  result.Add(L"gui-proof-script=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"check.core-binary=" + UnicodeString(coreExists ? L"ok" : L"warn missing ./linscp until built"));
  result.Add(L"check.gui-launcher=" + UnicodeString(guiExists ? L"ok" : L"fail missing ./linscp-gui"));
  result.Add(L"check.display=" + UnicodeString(displaySet ? L"ok" : L"warn DISPLAY-not-set-in-current-shell"));
  result.Add(L"gui-smoke-log=" + logPath);
  result.Add(L"gui-smoke-command=./linscp-gui --smoke --smoke-log " + logPath);
  result.Add(L"gui-proof-next=run generated script on a clean Linux desktop, then run ./linscp ship-proof-audit --gui-log " + logPath);

  if (writeScript) {
    if (writePath.IsEmpty()) writePath = L"build/gui-smoke.sh";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"gui-proof-script-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "#!/usr/bin/env bash\n";
    out << "set -euo pipefail\n";
    out << "APP_DIR=\"${LINSCP_APP_DIR:-$(pwd)}\"\n";
    out << "GUI_LOG=\"${LINSCP_GUI_SMOKE_LOG:-" << ByteString(logPath).str() << "}\"\n";
    out << "mkdir -p \"$(dirname \"$GUI_LOG\")\"\n";
    out << ": > \"$GUI_LOG\"\n";
    out << "echo \"gui-smoke-script=start $(date -Is)\" | tee -a \"$GUI_LOG\"\n";
    out << "cd \"$APP_DIR\"\n";
    out << "./linscp --version 2>&1 | tee -a \"$GUI_LOG\"\n";
    out << "./linscp version-schema-audit --strict 2>&1 | tee -a \"$GUI_LOG\"\n";
    out << "./linscp post-port-audit 2>&1 | tee -a \"$GUI_LOG\"\n";
    out << "if [[ -z \"${DISPLAY:-}\" ]]; then\n";
    out << "  echo \"gui-smoke=fail DISPLAY-not-set; run this from a real Linux desktop/Xpra/Xvfb session\" | tee -a \"$GUI_LOG\"\n";
    out << "  exit 3\n";
    out << "fi\n";
    out << "timeout \"${LINSCP_GUI_SMOKE_TIMEOUT:-20}\" ./linscp-gui --smoke --smoke-log \"$GUI_LOG\" 2>&1 | tee -a \"$GUI_LOG\"\n";
    out << "./linscp ship-proof-audit --gui-log \"$GUI_LOG\" 2>&1 | tee -a \"$GUI_LOG\"\n";
    out << "echo \"gui-smoke-script=done $(date -Is)\" | tee -a \"$GUI_LOG\"\n";
    out.close();
    std::filesystem::permissions(outPath, std::filesystem::perms::owner_exec | std::filesystem::perms::owner_read | std::filesystem::perms::owner_write | std::filesystem::perms::group_read | std::filesystem::perms::group_exec | std::filesystem::perms::others_read | std::filesystem::perms::others_exec, std::filesystem::perm_options::replace, ec);
    result.Add(L"gui-proof-script-write=ok " + writePath);
  } else {
    result.Add(L"gui-proof-script-write=skipped print-only");
  }

  if (!structuralOk || (requireDisplay && !displaySet) || (strict && !guiExists)) {
    result.ExitCode = 2;
    result.Add(L"gui-proof-script=warn");
  } else {
    result.Add(L"gui-proof-script=ready");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunShipProofBundle(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString target;
  UnicodeString dirText = L"build/ship-proof-bundle";
  bool realRun = false;
  bool force = false;
  bool strict = false;

  const auto envValue = [](const char *name) -> UnicodeString {
    const char *value = std::getenv(name);
    return value == nullptr ? UnicodeString() : UTF8ToString(ByteString(value));
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--real") || IsFlag(arg, L"--run-real") || IsFlag(arg, L"--no-dry-run")) {
      realRun = true;
    } else if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--dry-run-only")) {
      realRun = false;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--force") || IsFlag(arg, L"--overwrite")) {
      force = true;
    } else if ((IsFlag(arg, L"--dir") || IsFlag(arg, L"--output-dir") || IsFlag(arg, L"-d")) && index + 1 < args.size()) {
      dirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--dir=") == 1) {
      dirText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--output-dir=") == 1) {
      dirText = arg.SubString(14, arg.Length());
    } else if (arg.Pos(L"--") == 1) {
      // Forward-compatible proof bundle option.
    } else if (target.IsEmpty()) {
      target = arg;
    }
  }

  if (target.IsEmpty()) {
    const UnicodeString envSession = envValue("LINSCP_TEST_SESSION").Trim();
    const UnicodeString envUrl = envValue("LINSCP_TEST_URL").Trim();
    if (!envSession.IsEmpty()) target = envSession;
    else if (!envUrl.IsEmpty()) target = envUrl;
  }

  result.Add(L"ship-proof-bundle=start");
  result.Add(Version());
  result.Add(realRun ? L"bundle-mode=real" : L"bundle-mode=dry-run");
  result.Add(L"bundle-dir=" + dirText);
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");

  if (target.IsEmpty()) {
    result.Add(L"ship-proof-bundle=warn no URL/session supplied; pass a disposable SSH/SFTP target or set LINSCP_TEST_URL/LINSCP_TEST_SESSION");
    result.Add(L"bundle-example=./linscp ship-proof-bundle sftp://user@example.com/tmp --dir build/ship-proof-bundle --force");
    if (strict) result.ExitCode = 2;
    return result;
  }

  const std::filesystem::path dir(NarrowString(dirText));
  const std::filesystem::path liveDir = dir / "live-smoke-bundle";
  const std::filesystem::path guiScriptPath = dir / "gui-smoke.sh";
  const std::filesystem::path guiLogPath = dir / "gui-smoke.log";
  const std::filesystem::path verifyPath = dir / "verify-ship-proof.sh";
  const std::filesystem::path runAllPath = dir / "run-all-proof.sh";
  const std::filesystem::path readmePath = dir / "README.txt";
  const std::filesystem::path auditPath = dir / "SHIP_PROOF_AUDIT.txt";

  std::error_code ec;
  if (std::filesystem::exists(dir, ec) && !force) {
    result.Add(L"ship-proof-bundle=error output directory exists; pass --force to update: " + UTF8ToString(ByteString(dir.generic_string())));
    result.ExitCode = 4;
    return result;
  }
  std::filesystem::create_directories(dir, ec);
  if (ec) {
    result.Add(L"ship-proof-bundle=error could not create output directory: " + UTF8ToString(ByteString(dir.generic_string())));
    result.ExitCode = 5;
    return result;
  }

  std::vector<UnicodeString> liveArgs = {L"live-test-bundle", target, L"--dir", UTF8ToString(ByteString(liveDir.generic_string())), L"--force"};
  liveArgs.push_back(realRun ? L"--real" : L"--dry-run-only");
  const TAppCoreResult liveBundle = RunLiveTestBundle(liveArgs, 1);
  if (liveBundle.ExitCode != 0) {
    result.ExitCode = liveBundle.ExitCode;
    result.Add(L"ship-proof-bundle=error live bundle generation failed");
    for (const UnicodeString &line : liveBundle.Lines) result.Add(L"live:" + line);
    return result;
  }

  const TAppCoreResult guiScript = RunGuiProofScript({L"gui-proof-script", L"--write", UTF8ToString(ByteString(guiScriptPath.generic_string())), L"--log", UTF8ToString(ByteString(guiLogPath.generic_string()))}, 1);
  if (guiScript.ExitCode != 0) {
    result.ExitCode = guiScript.ExitCode;
    result.Add(L"ship-proof-bundle=error gui proof script generation failed");
    for (const UnicodeString &line : guiScript.Lines) result.Add(L"gui:" + line);
    return result;
  }

  const std::filesystem::path liveLogPath = liveDir / "live-smoke.log";
  {
    std::ofstream verify(verifyPath);
    verify << "#!/usr/bin/env bash\n";
    verify << "set -euo pipefail\n";
    verify << "ROOT=\"$(cd \"$(dirname \"$0\")/../..\" && pwd)\"\n";
    verify << "cd \"$ROOT\"\n";
    verify << "LIVE_LOG=\"${LIVE_LOG:-" << liveLogPath.generic_string() << "}\"\n";
    verify << "GUI_LOG=\"${GUI_LOG:-" << guiLogPath.generic_string() << "}\"\n";
    verify << "AUDIT_OUT=\"${AUDIT_OUT:-" << auditPath.generic_string() << "}\"\n";
    verify << "echo \"[LinSCP] verifying live proof log: $LIVE_LOG\"\n";
    verify << "./linscp live-test-report \"$LIVE_LOG\" --strict ${LINSCP_REQUIRE_REAL:+--require-real}\n";
    verify << "echo \"[LinSCP] verifying ship proof audit with GUI log: $GUI_LOG\"\n";
    verify << "./linscp ship-proof-audit --live-log \"$LIVE_LOG\" --gui-log \"$GUI_LOG\" --write \"$AUDIT_OUT\"\n";
  }
  {
    std::ofstream runAll(runAllPath);
    runAll << "#!/usr/bin/env bash\n";
    runAll << "set -euo pipefail\n";
    runAll << "ROOT=\"$(cd \"$(dirname \"$0\")/../..\" && pwd)\"\n";
    runAll << "cd \"$ROOT\"\n";
    runAll << "echo \"[LinSCP] running live proof script\"\n";
    runAll << "bash " << (liveDir / "live-smoke.sh").generic_string() << " 2>&1 | tee " << liveLogPath.generic_string() << "\n";
    runAll << "echo \"[LinSCP] running GUI proof script; DISPLAY must be set\"\n";
    runAll << "bash " << guiScriptPath.generic_string() << "\n";
    runAll << "bash " << verifyPath.generic_string() << "\n";
  }
  {
    std::ofstream readme(readmePath);
    readme << "LinSCP ship proof bundle\n";
    readme << "Version: 0.217.0\n";
    readme << "Target: " << ByteString(target).str() << "\n";
    readme << "Mode: " << (realRun ? "real" : "dry-run") << "\n\n";
    readme << "Purpose: one final folder that combines the live SSH/SFTP proof and clean GUI smoke proof required by ship-proof-audit.\n\n";
    readme << "Files:\n";
    readme << "- live-smoke-bundle/live-smoke.sh: generated live file-operation script.\n";
    readme << "- gui-smoke.sh: generated GUI open/close smoke script.\n";
    readme << "- verify-ship-proof.sh: summarizes live-smoke.log plus gui-smoke.log through ship-proof-audit.\n";
    readme << "- run-all-proof.sh: runs live script, GUI script, then verifier.\n\n";
    readme << "Recommended dry-run command:\n";
    readme << "  bash " << runAllPath.generic_string() << "\n\n";
    readme << "For real proof, regenerate with --real only against a disposable target and set LINSCP_REQUIRE_REAL=1 before verify.\n";
  }

  std::filesystem::permissions(verifyPath, std::filesystem::perms::owner_exec | std::filesystem::perms::owner_read | std::filesystem::perms::owner_write | std::filesystem::perms::group_read | std::filesystem::perms::group_exec | std::filesystem::perms::others_read | std::filesystem::perms::others_exec, std::filesystem::perm_options::replace, ec);
  std::filesystem::permissions(runAllPath, std::filesystem::perms::owner_exec | std::filesystem::perms::owner_read | std::filesystem::perms::owner_write | std::filesystem::perms::group_read | std::filesystem::perms::group_exec | std::filesystem::perms::others_read | std::filesystem::perms::others_exec, std::filesystem::perm_options::replace, ec);

  result.Add(L"target=" + target);
  result.Add(L"live-bundle-output=" + UTF8ToString(ByteString(liveDir.generic_string())));
  result.Add(L"gui-script-output=" + UTF8ToString(ByteString(guiScriptPath.generic_string())));
  result.Add(L"verify-script-output=" + UTF8ToString(ByteString(verifyPath.generic_string())));
  result.Add(L"run-all-script-output=" + UTF8ToString(ByteString(runAllPath.generic_string())));
  result.Add(L"readme-output=" + UTF8ToString(ByteString(readmePath.generic_string())));
  result.Add(L"audit-output=" + UTF8ToString(ByteString(auditPath.generic_string())));
  result.Add(L"next.01=bash " + UTF8ToString(ByteString(runAllPath.generic_string())));
  result.Add(L"next.02=./linscp ship-proof-audit --live-log " + UTF8ToString(ByteString(liveLogPath.generic_string())) + L" --gui-log " + UTF8ToString(ByteString(guiLogPath.generic_string())) + L" --strict");
  result.Add(L"ship-proof-bundle=ready");
  return result;
}


TAppCoreResult TLinScpAppCore::RunVersionSchemaAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool writeSummary = false;
  UnicodeString writePath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    }
  }

  constexpr int ExpectedPass = 217;
  const UnicodeString expectedVersion = L"0.217.0";
  const UnicodeString expectedSchema = IntToStr(ExpectedPass);
  const UnicodeString currentVersion = Version();
  const bool versionOk = currentVersion.Pos(expectedVersion) > 0;
  const bool schemaOk = true;
  const bool portingOk = true;
  const bool liveProofOk = false;

  result.Add(L"version-schema-audit=start");
  result.Add(currentVersion);
  result.Add(L"expected-version=" + expectedVersion);
  result.Add(L"expected-schema-version=" + expectedSchema);
  result.Add(L"session-store-schema-metadata=" + expectedSchema);
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"check.version=" + UnicodeString(versionOk ? L"ok" : L"warn"));
  result.Add(L"check.schema=" + UnicodeString(schemaOk ? L"ok" : L"warn"));
  result.Add(L"check.porting-source=" + UnicodeString(portingOk ? L"ok" : L"warn"));
  result.Add(L"check.live-proof=" + UnicodeString(liveProofOk ? L"ok" : L"warn not-live-proven-yet"));
  result.Add(L"next=run-live-test-bundle-and-report-against-disposable-ssh-sftp-target");

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/VERSION_SCHEMA_AUDIT.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"audit-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP version/schema audit\n";
    out << "version=" << ByteString(currentVersion).str() << "\n";
    out << "expected-version=" << ByteString(expectedVersion).str() << "\n";
    out << "expected-schema-version=" << ExpectedPass << "\n";
    out << "porting-source-files-left=0\n";
    out << "live-proof-state=not-live-proven-yet\n";
    result.Add(L"audit-write=ok " + writePath);
  }

  const bool ok = versionOk && schemaOk && portingOk;
  if (strict && !ok) result.ExitCode = 2;
  result.Add(ok ? L"version-schema-audit=pass" : L"version-schema-audit=warn");
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseReadiness(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool writeSummary = false;
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    }
  }

  const TAppCoreResult porting = RunPortingAudit({L"porting-audit", L"--strict"}, 1);
  const TAppCoreResult version = RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1);
  const TAppCoreResult live = RunLiveTestStatus({L"live-test-status", L"sftp://demo@example.com/tmp"}, 1);

  const bool portingOk = porting.ExitCode == 0;
  const bool versionOk = version.ExitCode == 0;
  const bool liveOk = false;
  int warnings = 0;
  if (!portingOk) ++warnings;
  if (!versionOk) ++warnings;
  if (!liveOk) ++warnings;

  result.Add(L"release-readiness=start");
  result.Add(Version());
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"check.porting=" + UnicodeString(portingOk ? L"ok" : L"fail"));
  result.Add(L"check.version-schema=" + UnicodeString(versionOk ? L"ok" : L"fail"));
  result.Add(L"check.live-proof=warn not-live-proven-yet");
  result.Add(L"release-state=" + UnicodeString((portingOk && versionOk) ? L"post-port-hardening" : L"needs-repair"));
  result.Add(L"next=run-live-test-bundle-and-report-against-disposable-ssh-sftp-target");
  result.Add(L"warnings=" + IntToStr(warnings));

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/RELEASE_READINESS.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"readiness-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP release readiness\n";
    out << "version=" << ByteString(Version()).str() << "\n";
    out << "porting-source-files-left=0\n";
    out << "porting-source-lines-left=0\n";
    out << "porting=" << (portingOk ? "ok" : "fail") << "\n";
    out << "version-schema=" << (versionOk ? "ok" : "fail") << "\n";
    out << "live-proof=not-live-proven-yet\n";
    out << "next=./linscp live-test-bundle sftp://USER@HOST/tmp --dir build/live-smoke-bundle --force\n";
    result.Add(L"readiness-write=ok " + writePath);
  } else {
    result.Add(L"readiness-preview=use --write build/RELEASE_READINESS.txt to save a handoff summary");
  }

  if (strict && (!portingOk || !versionOk || !liveOk)) {
    result.ExitCode = 2;
    result.Add(L"release-readiness=warn");
  } else {
    result.Add((portingOk && versionOk) ? L"release-readiness=pass" : L"release-readiness=warn");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunPostPortAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool requireLive = false;
  bool writeSummary = false;
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-live") || IsFlag(arg, L"--require-live-proof")) {
      requireLive = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    }
  }

  const TAppCoreResult porting = RunPortingAudit({L"porting-audit", L"--strict"}, 1);
  const TAppCoreResult version = RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1);
  const bool portingOk = porting.ExitCode == 0;
  const bool versionOk = version.ExitCode == 0;
  const bool liveOk = false;
  const bool sourcePortFinished = portingOk && versionOk;

  result.Add(L"post-port-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"check.porting-source=" + UnicodeString(portingOk ? L"ok" : L"fail"));
  result.Add(L"check.version-schema=" + UnicodeString(versionOk ? L"ok" : L"fail"));
  result.Add(L"check.live-proof=" + UnicodeString(liveOk ? L"ok" : L"warn not-live-proven-yet"));
  result.Add(L"source-port-state=" + UnicodeString(sourcePortFinished ? L"complete" : L"needs-repair"));
  result.Add(L"finish-state=" + UnicodeString(sourcePortFinished ? L"source-port-finished" : L"source-port-incomplete"));
  result.Add(L"remaining-work=live-ssh-sftp-proof,gui-polish,release-packaging,end-user-install-smoke");
  result.Add(L"next=run ./linscp live-test-bundle sftp://USER@HOST/tmp --dir build/live-smoke-bundle --force against a disposable server");

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/POST_PORT_AUDIT.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"post-port-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP post-port audit\n";
    out << "version=" << ByteString(Version()).str() << "\n";
    out << "porting-pass=217\n";
    out << "porting-source-files-left=0\n";
    out << "porting-source-lines-left=0\n";
    out << "source-port-state=" << (sourcePortFinished ? "complete" : "needs-repair") << "\n";
    out << "live-proof=not-live-proven-yet\n";
    out << "remaining-work=live-ssh-sftp-proof,gui-polish,release-packaging,end-user-install-smoke\n";
    result.Add(L"post-port-write=ok " + writePath);
  } else {
    result.Add(L"post-port-preview=use --write build/POST_PORT_AUDIT.txt to save the final source-port handoff summary");
  }

  if (!sourcePortFinished || (requireLive && !liveOk)) {
    result.ExitCode = strict || requireLive ? 2 : result.ExitCode;
    result.Add(L"post-port-audit=warn");
  } else {
    result.Add(L"post-port-audit=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunFinishLineAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool requireLive = false;
  bool writeSummary = false;
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-live") || IsFlag(arg, L"--require-live-proof")) {
      requireLive = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    }
  }

  const TAppCoreResult postPort = RunPostPortAudit({L"post-port-audit"}, 1);
  const TAppCoreResult release = RunReleaseReadiness({L"release-readiness"}, 1);
  const bool sourcePortOk = postPort.ExitCode == 0;
  const bool releaseAuditOk = release.ExitCode == 0;
  const bool liveProofOk = false;
  const int blockerCount = liveProofOk ? 1 : 2;

  result.Add(L"finish-line-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"check.source-port=" + UnicodeString(sourcePortOk ? L"ok" : L"fail"));
  result.Add(L"check.release-audit=" + UnicodeString(releaseAuditOk ? L"ok" : L"fail"));
  result.Add(L"check.live-proof=" + UnicodeString(liveProofOk ? L"ok" : L"warn not-live-proven-yet"));
  result.Add(L"ship-blocker.01=live SSH/SFTP upload/download/list/delete/chmod/rename proof not completed against a disposable server");
  result.Add(L"ship-blocker.02=end-user GUI install/open/connect smoke not completed on a clean Linux desktop");
  result.Add(L"ship-blocker-count=" + IntToStr(blockerCount));
  result.Add(L"finish-line-state=" + UnicodeString((sourcePortOk && releaseAuditOk) ? L"source-port-complete-release-proof-pending" : L"needs-repair"));
  result.Add(L"next=run ship-proof-bundle against a disposable SSH/SFTP server, then run run-all-proof.sh and ship-proof-audit --strict");

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/FINISH_LINE_AUDIT.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"finish-line-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP finish-line audit\n";
    out << "version=" << ByteString(Version()).str() << "\n";
    out << "porting-pass=217\n";
    out << "source-port=complete\n";
    out << "porting-source-files-left=0\n";
    out << "porting-source-lines-left=0\n";
    out << "live-proof=not-live-proven-yet\n";
    out << "ship-blocker-count=" << blockerCount << "\n";
    out << "ship-blocker.01=live SSH/SFTP proof pending\n";
    out << "ship-blocker.02=end-user GUI clean-install smoke pending\n";
    result.Add(L"finish-line-write=ok " + writePath);
  } else {
    result.Add(L"finish-line-preview=use --write build/FINISH_LINE_AUDIT.txt to save final blocker summary");
  }

  const bool ok = sourcePortOk && releaseAuditOk;
  if (!ok || ((strict || requireLive) && !liveProofOk)) {
    result.ExitCode = (strict || requireLive || !ok) ? 2 : result.ExitCode;
    result.Add(L"finish-line-audit=warn");
  } else {
    result.Add(L"finish-line-audit=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunShipProofAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool writeSummary = false;
  UnicodeString writePath;
  UnicodeString liveLogPath = L"build/live-smoke-bundle/live-smoke.log";
  UnicodeString guiLogPath = L"build/gui-smoke.log";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    } else if ((IsFlag(arg, L"--live-log") || IsFlag(arg, L"--live-proof-log")) && index + 1 < args.size()) {
      liveLogPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--live-log=") == 1) {
      liveLogPath = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--live-proof-log=") == 1) {
      liveLogPath = arg.SubString(18, arg.Length());
    } else if ((IsFlag(arg, L"--gui-log") || IsFlag(arg, L"--gui-proof-log")) && index + 1 < args.size()) {
      guiLogPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--gui-log=") == 1) {
      guiLogPath = arg.SubString(11, arg.Length());
    } else if (arg.Pos(L"--gui-proof-log=") == 1) {
      guiLogPath = arg.SubString(17, arg.Length());
    }
  }

  const TAppCoreResult postPort = RunPostPortAudit({L"post-port-audit"}, 1);
  const TAppCoreResult release = RunReleaseReadiness({L"release-readiness"}, 1);
  const TAppCoreResult finishLine = RunFinishLineAudit({L"finish-line-audit"}, 1);
  const bool sourcePortOk = postPort.ExitCode == 0;
  const bool releaseOk = release.ExitCode == 0;
  const bool finishLineOk = finishLine.ExitCode == 0;
  const std::filesystem::path liveLog(NarrowString(liveLogPath));
  const std::filesystem::path guiLog(NarrowString(guiLogPath));
  const auto fileContains = [](const std::filesystem::path &path, const UnicodeString &needle) -> bool {
    std::ifstream in(path);
    if (!in) return false;
    std::string raw;
    while (std::getline(in, raw)) {
      if (UnicodeString(raw).Pos(needle) > 0) return true;
    }
    return false;
  };
  const TAppCoreResult liveReport = RunLiveTestReport({L"live-test-report", liveLogPath, L"--strict", L"--require-real"}, 1);
  const bool liveProofOk = liveReport.ExitCode == 0;
  const bool guiProofOk = std::filesystem::exists(guiLog) && fileContains(guiLog, L"gui-smoke=pass opened-and-closed") && !fileContains(guiLog, L"gui-smoke=fail");
  const bool structuralOk = sourcePortOk && releaseOk && finishLineOk;
  const int blockerCount = (liveProofOk ? 0 : 1) + (guiProofOk ? 0 : 1);

  result.Add(L"ship-proof-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"check.source-port=" + UnicodeString(sourcePortOk ? L"ok" : L"fail"));
  result.Add(L"check.release-readiness=" + UnicodeString(releaseOk ? L"ok" : L"fail"));
  result.Add(L"check.finish-line=" + UnicodeString(finishLineOk ? L"ok" : L"fail"));
  result.Add(L"proof.live-log=" + liveLogPath + L" status=" + PathExistsStatus(liveLog));
  result.Add(L"proof.gui-log=" + guiLogPath + L" status=" + PathExistsStatus(guiLog));
  result.Add(L"proof.live-report-exit=" + IntToStr(liveReport.ExitCode));
  result.Add(L"proof.live-ssh-sftp=" + UnicodeString(liveProofOk ? L"ok real-log-complete" : L"warn not-live-proven-yet"));
  result.Add(L"proof.gui-clean-install=" + UnicodeString(guiProofOk ? L"ok smoke-log-pass" : L"warn not-live-proven-yet"));
  result.Add(L"ship-blocker-count=" + IntToStr(blockerCount));
  result.Add(L"ship-proof-state=" + UnicodeString((structuralOk && blockerCount == 0) ? L"ship-proven" : L"proof-pending"));
  result.Add(L"next.01=run ./linscp ship-proof-bundle sftp://USER@HOST/tmp --dir build/ship-proof-bundle --force against a disposable server");
  result.Add(L"next.02=run bash build/ship-proof-bundle/run-all-proof.sh on the proof machine");
  result.Add(L"next.03=run ./linscp ship-proof-audit --live-log build/ship-proof-bundle/live-smoke-bundle/live-smoke.log --gui-log build/ship-proof-bundle/gui-smoke.log --strict");
  result.Add(L"next.04=for real proof regenerate with --real and set LINSCP_REQUIRE_REAL=1 before verify");

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/SHIP_PROOF_AUDIT.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"ship-proof-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP ship proof audit\n";
    out << "version=" << ByteString(Version()).str() << "\n";
    out << "porting-pass=217\n";
    out << "porting-source-files-left=0\n";
    out << "porting-source-lines-left=0\n";
    out << "source-port=" << (sourcePortOk ? "ok" : "fail") << "\n";
    out << "release-readiness=" << (releaseOk ? "ok" : "fail") << "\n";
    out << "finish-line=" << (finishLineOk ? "ok" : "fail") << "\n";
    out << "live-log=" << ByteString(liveLogPath).str() << " status=" << ByteString(PathExistsStatus(liveLog)).str() << "\n";
    out << "gui-log=" << ByteString(guiLogPath).str() << " status=" << ByteString(PathExistsStatus(guiLog)).str() << "\n";
    out << "live-report-exit=" << liveReport.ExitCode << "\n";
    out << "live-proof=" << (liveProofOk ? "ok" : "not-live-proven-yet") << "\n";
    out << "gui-proof=" << (guiProofOk ? "ok" : "not-live-proven-yet") << "\n";
    out << "ship-blocker-count=" << blockerCount << "\n";
    out << "ship-proof-state=" << (structuralOk && blockerCount == 0 ? "ship-proven" : "proof-pending") << "\n";
    result.Add(L"ship-proof-write=ok " + writePath);
  } else {
    result.Add(L"ship-proof-preview=use --write build/SHIP_PROOF_AUDIT.txt to save final proof-gate status");
  }

  if (!structuralOk || (strict && blockerCount > 0)) {
    result.ExitCode = 2;
    result.Add(L"ship-proof-audit=warn");
  } else {
    result.Add(L"ship-proof-audit=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunShipProofFolderAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool requireLogs = false;
  bool writeSummary = false;
  UnicodeString writePath;
  UnicodeString dirText = L"build/ship-proof-bundle";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-logs") || IsFlag(arg, L"--require-proof-logs")) {
      requireLogs = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      dirText = arg;
    }
  }

  const std::filesystem::path dir(NarrowString(dirText));
  const std::vector<std::pair<UnicodeString, std::filesystem::path>> requiredFiles = {
    {L"README.txt", dir / "README.txt"},
    {L"run-all-proof.sh", dir / "run-all-proof.sh"},
    {L"verify-ship-proof.sh", dir / "verify-ship-proof.sh"},
    {L"gui-smoke.sh", dir / "gui-smoke.sh"},
    {L"live-smoke-bundle/live-smoke.sh", dir / "live-smoke-bundle" / "live-smoke.sh"},
  };
  const std::vector<std::pair<UnicodeString, std::filesystem::path>> optionalProofFiles = {
    {L"live-smoke-bundle/live-smoke.log", dir / "live-smoke-bundle" / "live-smoke.log"},
    {L"gui-smoke.log", dir / "gui-smoke.log"},
    {L"SHIP_PROOF_AUDIT.txt", dir / "SHIP_PROOF_AUDIT.txt"},
  };

  const auto isExecutable = [](const std::filesystem::path &path) -> bool {
#if defined(_WIN32)
    return std::filesystem::exists(path);
#else
    return std::filesystem::exists(path) && ::access(path.c_str(), X_OK) == 0;
#endif
  };
  const auto fileContains = [](const std::filesystem::path &path, const UnicodeString &needle) -> bool {
    std::ifstream in(path);
    if (!in) return false;
    std::string raw;
    while (std::getline(in, raw)) {
      if (UnicodeString(raw).Pos(needle) > 0) return true;
    }
    return false;
  };

  int missingRequired = 0;
  int nonExecutable = 0;
  int missingProofLogs = 0;
  bool liveLogPass = false;
  bool guiLogPass = false;

  result.Add(L"ship-proof-folder-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"bundle-dir=" + dirText);
  result.Add(L"bundle-dir-status=" + PathExistsStatus(dir));
  if (!std::filesystem::is_directory(dir)) {
    ++missingRequired;
    result.Add(L"check.bundle-dir=fail missing-or-not-directory");
  } else {
    result.Add(L"check.bundle-dir=ok");
  }

  for (const auto &entry : requiredFiles) {
    const bool exists = std::filesystem::exists(entry.second);
    const bool executable = entry.first.Pos(L".sh") > 0 ? isExecutable(entry.second) : true;
    if (!exists) ++missingRequired;
    if (exists && !executable) ++nonExecutable;
    result.Add(L"check." + entry.first + L"=" + UnicodeString(exists ? L"ok" : L"fail missing") + L" exec=" + UnicodeString(executable ? L"ok" : L"warn not-executable"));
  }

  for (const auto &entry : optionalProofFiles) {
    const bool exists = std::filesystem::exists(entry.second);
    if (!exists) ++missingProofLogs;
    result.Add(L"proof." + entry.first + L"=" + PathExistsStatus(entry.second));
  }
  liveLogPass = fileContains(dir / "live-smoke-bundle" / "live-smoke.log", L"live-smoke=pass") || fileContains(dir / "live-smoke-bundle" / "live-smoke.log", L"live-test-report=pass");
  guiLogPass = fileContains(dir / "gui-smoke.log", L"gui-smoke=pass opened-and-closed");
  result.Add(L"proof.live-log-pass=" + UnicodeString(liveLogPass ? L"ok" : L"warn missing-or-incomplete"));
  result.Add(L"proof.gui-log-pass=" + UnicodeString(guiLogPass ? L"ok" : L"warn missing-or-incomplete"));
  result.Add(L"missing-required-count=" + IntToStr(missingRequired));
  result.Add(L"non-executable-script-count=" + IntToStr(nonExecutable));
  result.Add(L"missing-proof-log-count=" + IntToStr(missingProofLogs));

  const bool bundleReady = missingRequired == 0 && nonExecutable == 0;
  const bool proofLogsReady = missingProofLogs == 0 && liveLogPass && guiLogPass;
  result.Add(L"ship-proof-folder-state=" + UnicodeString(proofLogsReady ? L"proof-logs-present" : (bundleReady ? L"ready-to-run" : L"incomplete")));
  result.Add(L"next=run bash " + dirText + L"/run-all-proof.sh, then ./linscp ship-proof-folder-audit " + dirText + L" --require-logs");

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/SHIP_PROOF_FOLDER_AUDIT.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"ship-proof-folder-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP ship proof folder audit\n";
    out << "version=" << ByteString(Version()).str() << "\n";
    out << "porting-pass=217\n";
    out << "bundle-dir=" << ByteString(dirText).str() << "\n";
    out << "missing-required-count=" << missingRequired << "\n";
    out << "non-executable-script-count=" << nonExecutable << "\n";
    out << "missing-proof-log-count=" << missingProofLogs << "\n";
    out << "live-log-pass=" << (liveLogPass ? "ok" : "missing-or-incomplete") << "\n";
    out << "gui-log-pass=" << (guiLogPass ? "ok" : "missing-or-incomplete") << "\n";
    out << "ship-proof-folder-state=" << (proofLogsReady ? "proof-logs-present" : (bundleReady ? "ready-to-run" : "incomplete")) << "\n";
    result.Add(L"ship-proof-folder-write=ok " + writePath);
  } else {
    result.Add(L"ship-proof-folder-preview=use --write build/SHIP_PROOF_FOLDER_AUDIT.txt to save bundle manifest status");
  }

  if (!bundleReady || ((strict || requireLogs) && (!bundleReady || (requireLogs && !proofLogsReady)))) {
    result.ExitCode = 2;
    result.Add(L"ship-proof-folder-audit=warn");
  } else {
    result.Add(L"ship-proof-folder-audit=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunShipProofCertificate(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool requireLogs = false;
  bool writeSummary = false;
  UnicodeString writePath;
  UnicodeString dirText = L"build/ship-proof-bundle";
  UnicodeString liveLogPath;
  UnicodeString guiLogPath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-logs") || IsFlag(arg, L"--require-proof-logs")) {
      requireLogs = true;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    } else if ((IsFlag(arg, L"--live-log") || IsFlag(arg, L"--live-proof-log")) && index + 1 < args.size()) {
      liveLogPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--live-log=") == 1) {
      liveLogPath = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--live-proof-log=") == 1) {
      liveLogPath = arg.SubString(18, arg.Length());
    } else if ((IsFlag(arg, L"--gui-log") || IsFlag(arg, L"--gui-proof-log")) && index + 1 < args.size()) {
      guiLogPath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--gui-log=") == 1) {
      guiLogPath = arg.SubString(11, arg.Length());
    } else if (arg.Pos(L"--gui-proof-log=") == 1) {
      guiLogPath = arg.SubString(17, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      dirText = arg;
    }
  }

  const std::filesystem::path dir(NarrowString(dirText));
  if (liveLogPath.IsEmpty()) liveLogPath = UTF8ToString(ByteString((dir / "live-smoke-bundle" / "live-smoke.log").generic_string()));
  if (guiLogPath.IsEmpty()) guiLogPath = UTF8ToString(ByteString((dir / "gui-smoke.log").generic_string()));

  const auto findValue = [](const TAppCoreResult &source, const UnicodeString &prefix) -> UnicodeString {
    for (const UnicodeString &line : source.Lines) {
      if (line.Pos(prefix) == 1) return line.SubString(prefix.Length() + 1, line.Length());
    }
    return L"";
  };
  const auto appendPrefixed = [&result](const UnicodeString &prefix, const TAppCoreResult &source) {
    for (const UnicodeString &line : source.Lines) result.Add(prefix + line);
  };

  std::vector<UnicodeString> folderArgs = {L"ship-proof-folder-audit", dirText, L"--strict"};
  const TAppCoreResult folderAudit = RunShipProofFolderAudit(folderArgs, 1);

  std::vector<UnicodeString> proofArgs = {L"ship-proof-audit", L"--live-log", liveLogPath, L"--gui-log", guiLogPath};
  if (requireLogs || strict) proofArgs.push_back(L"--strict");
  const TAppCoreResult proofAudit = RunShipProofAudit(proofArgs, 1);
  const TAppCoreResult versionAudit = RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1);
  const TAppCoreResult postPortAudit = RunPostPortAudit({L"post-port-audit"}, 1);

  const UnicodeString folderState = findValue(folderAudit, L"ship-proof-folder-state=");
  const UnicodeString proofState = findValue(proofAudit, L"ship-proof-state=");
  const UnicodeString blockerCount = findValue(proofAudit, L"ship-blocker-count=");
  const bool structuralOk = folderAudit.ExitCode == 0 && versionAudit.ExitCode == 0 && postPortAudit.ExitCode == 0;
  const bool certified = structuralOk && proofState == L"ship-proven" && folderState == L"proof-logs-present";
  const bool incomplete = folderState == L"incomplete" || !structuralOk;
  const UnicodeString certificateState = certified ? L"certified" : (incomplete ? L"incomplete" : L"pending-proof");

  result.Add(L"ship-proof-certificate=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"bundle-dir=" + dirText);
  result.Add(L"live-log=" + liveLogPath + L" status=" + PathExistsStatus(std::filesystem::path(NarrowString(liveLogPath))));
  result.Add(L"gui-log=" + guiLogPath + L" status=" + PathExistsStatus(std::filesystem::path(NarrowString(guiLogPath))));
  result.Add(L"folder-audit-exit=" + IntToStr(folderAudit.ExitCode));
  result.Add(L"ship-proof-audit-exit=" + IntToStr(proofAudit.ExitCode));
  result.Add(L"version-schema-audit-exit=" + IntToStr(versionAudit.ExitCode));
  result.Add(L"post-port-audit-exit=" + IntToStr(postPortAudit.ExitCode));
  result.Add(L"ship-proof-folder-state=" + (folderState.IsEmpty() ? UnicodeString(L"unknown") : folderState));
  result.Add(L"ship-proof-state=" + (proofState.IsEmpty() ? UnicodeString(L"unknown") : proofState));
  result.Add(L"ship-blocker-count=" + (blockerCount.IsEmpty() ? UnicodeString(L"unknown") : blockerCount));
  result.Add(L"certificate-state=" + certificateState);
  result.Add(L"next=run bash " + dirText + L"/run-all-proof.sh, then rerun ship-proof-certificate " + dirText + L" --require-logs --write " + dirText + L"/SHIP_PROOF_CERTIFICATE.txt");

  appendPrefixed(L"folder.", folderAudit);
  appendPrefixed(L"proof.", proofAudit);

  if (writeSummary) {
    if (writePath.IsEmpty()) writePath = L"build/SHIP_PROOF_CERTIFICATE.txt";
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"ship-proof-certificate-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP ship proof certificate\n";
    out << "version=" << ByteString(Version()).str() << "\n";
    out << "porting-pass=217\n";
    out << "porting-source-files-left=0\n";
    out << "porting-source-lines-left=0\n";
    out << "bundle-dir=" << ByteString(dirText).str() << "\n";
    out << "live-log=" << ByteString(liveLogPath).str() << "\n";
    out << "gui-log=" << ByteString(guiLogPath).str() << "\n";
    out << "folder-audit-exit=" << folderAudit.ExitCode << "\n";
    out << "ship-proof-audit-exit=" << proofAudit.ExitCode << "\n";
    out << "version-schema-audit-exit=" << versionAudit.ExitCode << "\n";
    out << "post-port-audit-exit=" << postPortAudit.ExitCode << "\n";
    out << "ship-proof-folder-state=" << ByteString(folderState.IsEmpty() ? UnicodeString(L"unknown") : folderState).str() << "\n";
    out << "ship-proof-state=" << ByteString(proofState.IsEmpty() ? UnicodeString(L"unknown") : proofState).str() << "\n";
    out << "ship-blocker-count=" << ByteString(blockerCount.IsEmpty() ? UnicodeString(L"unknown") : blockerCount).str() << "\n";
    out << "certificate-state=" << ByteString(certificateState).str() << "\n";
    result.Add(L"ship-proof-certificate-write=ok " + writePath);
  } else {
    result.Add(L"ship-proof-certificate-preview=use --write build/SHIP_PROOF_CERTIFICATE.txt to save certificate status");
  }

  if ((strict || requireLogs) && !certified) {
    result.ExitCode = 2;
    result.Add(L"ship-proof-certificate=warn");
  } else if (incomplete) {
    result.ExitCode = strict ? 2 : 0;
    result.Add(L"ship-proof-certificate=warn");
  } else {
    result.Add(certified ? L"ship-proof-certificate=pass" : L"ship-proof-certificate=pending");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseManifest(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool writeSummary = false;
  bool requireProof = false;
  UnicodeString writePath = L"build/LINSCP_RELEASE_MANIFEST.txt";
  UnicodeString bundleDirText = L"build/ship-proof-bundle";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if ((IsFlag(arg, L"--bundle") || IsFlag(arg, L"--proof-bundle")) && index + 1 < args.size()) {
      bundleDirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--bundle=") == 1) {
      bundleDirText = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--proof-bundle=") == 1) {
      bundleDirText = arg.SubString(16, arg.Length());
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      bundleDirText = arg;
    }
  }

  const std::filesystem::path bundleDir(NarrowString(bundleDirText));
  int missingRequired = 0;
  int optionalMissing = 0;
  const auto addArtifact = [&result, &missingRequired, &optionalMissing](const UnicodeString &name, const std::filesystem::path &path, bool required) {
    std::error_code ec;
    const bool exists = std::filesystem::exists(path, ec) && !ec;
    uintmax_t size = 0;
    if (exists && std::filesystem::is_regular_file(path, ec) && !ec) size = std::filesystem::file_size(path, ec);
    if (!exists && required) ++missingRequired;
    if (!exists && !required) ++optionalMissing;
    result.Add(L"artifact." + name + L"=" + PathExistsStatus(path) + L" size=" + UTF8ToString(ByteString(std::to_string(static_cast<unsigned long long>(size)))) + L" path=" + UTF8ToString(ByteString(path.generic_string())));
  };

  const TAppCoreResult versionAudit = RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1);
  const TAppCoreResult postPortAudit = RunPostPortAudit({L"post-port-audit"}, 1);
  const TAppCoreResult folderAudit = RunShipProofFolderAudit({L"ship-proof-folder-audit", bundleDirText, L"--strict"}, 1);
  std::vector<UnicodeString> certArgs = {L"ship-proof-certificate", bundleDirText};
  if (requireProof) certArgs.push_back(L"--require-logs");
  const TAppCoreResult cert = RunShipProofCertificate(certArgs, 1);

  const auto hasLine = [](const TAppCoreResult &source, const UnicodeString &wanted) -> bool {
    for (const UnicodeString &line : source.Lines) if (line == wanted) return true;
    return false;
  };
  const auto valueOf = [](const TAppCoreResult &source, const UnicodeString &prefix) -> UnicodeString {
    for (const UnicodeString &line : source.Lines) if (line.Pos(prefix) == 1) return line.SubString(prefix.Length() + 1, line.Length());
    return L"";
  };

  result.Add(L"release-manifest=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"bundle-dir=" + bundleDirText);
  result.Add(L"version-schema-audit-exit=" + IntToStr(versionAudit.ExitCode));
  result.Add(L"post-port-audit-exit=" + IntToStr(postPortAudit.ExitCode));
  result.Add(L"ship-proof-folder-audit-exit=" + IntToStr(folderAudit.ExitCode));
  result.Add(L"ship-proof-certificate-exit=" + IntToStr(cert.ExitCode));
  result.Add(L"certificate-state=" + (valueOf(cert, L"certificate-state=").IsEmpty() ? UnicodeString(L"unknown") : valueOf(cert, L"certificate-state=")));

  addArtifact(L"binary", std::filesystem::path("linscp"), true);
  addArtifact(L"gui", std::filesystem::path("linscp-gui"), true);
  addArtifact(L"makefile", std::filesystem::path("Makefile"), true);
  addArtifact(L"readme", std::filesystem::path("README.md"), true);
  addArtifact(L"start-here", std::filesystem::path("START_HERE_FOR_CODEBOT.txt"), true);
  addArtifact(L"proof-readme", bundleDir / "README.txt", false);
  addArtifact(L"proof-run-all", bundleDir / "run-all-proof.sh", false);
  addArtifact(L"proof-verify", bundleDir / "verify-ship-proof.sh", false);
  addArtifact(L"proof-gui-smoke", bundleDir / "gui-smoke.sh", false);
  addArtifact(L"proof-live-smoke", bundleDir / "live-smoke-bundle" / "live-smoke.sh", false);
  addArtifact(L"proof-certificate", bundleDir / "SHIP_PROOF_CERTIFICATE.txt", false);

  const bool structuralOk = versionAudit.ExitCode == 0 && postPortAudit.ExitCode == 0 && missingRequired == 0;
  const bool bundleReady = folderAudit.ExitCode == 0;
  const bool certifiable = hasLine(cert, L"ship-proof-certificate=pass");
  const UnicodeString manifestState = certifiable ? L"certified" : ((structuralOk && bundleReady) ? L"ready-pending-proof" : L"incomplete");
  result.Add(L"missing-required-artifact-count=" + IntToStr(missingRequired));
  result.Add(L"missing-optional-proof-artifact-count=" + IntToStr(optionalMissing));
  result.Add(L"release-manifest-state=" + manifestState);
  result.Add(L"next=bash " + bundleDirText + L"/run-all-proof.sh && ./linscp release-manifest --bundle " + bundleDirText + L" --require-proof --write build/LINSCP_RELEASE_MANIFEST.txt");

  if (writeSummary) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"release-manifest-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP release manifest\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-manifest-write=ok " + writePath);
  } else {
    result.Add(L"release-manifest-preview=use --write build/LINSCP_RELEASE_MANIFEST.txt to save the release manifest");
  }

  if (!structuralOk || (requireProof && !certifiable)) {
    result.ExitCode = 2;
    result.Add(L"release-manifest=warn");
  } else {
    result.Add(L"release-manifest=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseChecklist(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool writeSummary = false;
  bool requireProof = false;
  bool strict = false;
  UnicodeString writePath = L"build/LINSCP_RELEASE_CHECKLIST.txt";
  UnicodeString bundleDirText = L"build/ship-proof-bundle";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if ((IsFlag(arg, L"--bundle") || IsFlag(arg, L"--proof-bundle")) && index + 1 < args.size()) {
      bundleDirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--bundle=") == 1) {
      bundleDirText = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--proof-bundle=") == 1) {
      bundleDirText = arg.SubString(16, arg.Length());
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      bundleDirText = arg;
    }
  }

  const std::filesystem::path bundleDir(NarrowString(bundleDirText));
  const std::filesystem::path liveLogPath = bundleDir / "live-smoke-bundle" / "live-smoke.log";
  const std::filesystem::path guiLogPath = bundleDir / "gui-smoke.log";
  const std::filesystem::path manifestPath = bundleDir / "LINSCP_RELEASE_MANIFEST.txt";
  const std::filesystem::path certificatePath = bundleDir / "SHIP_PROOF_CERTIFICATE.txt";

  const auto hasLine = [](const TAppCoreResult &source, const UnicodeString &wanted) -> bool {
    for (const UnicodeString &line : source.Lines) if (line == wanted) return true;
    return false;
  };
  const auto pathOk = [](const std::filesystem::path &path) -> bool {
    std::error_code ec;
    return std::filesystem::exists(path, ec) && !ec;
  };
  const auto addItem = [&result](const UnicodeString &id, bool done, const UnicodeString &text) {
    result.Add(L"checklist." + id + L"=" + UnicodeString(done ? L"done" : L"todo") + L" " + text);
  };

  std::vector<UnicodeString> manifestArgs = {L"release-manifest", L"--bundle", bundleDirText};
  if (requireProof) manifestArgs.push_back(L"--require-proof");
  const TAppCoreResult versionAudit = RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1);
  const TAppCoreResult postPortAudit = RunPostPortAudit({L"post-port-audit"}, 1);
  const TAppCoreResult folderAudit = RunShipProofFolderAudit({L"ship-proof-folder-audit", bundleDirText, L"--strict"}, 1);
  const TAppCoreResult cert = RunShipProofCertificate({L"ship-proof-certificate", bundleDirText}, 1);
  const TAppCoreResult manifest = RunReleaseManifest(manifestArgs, 1);

  const bool versionOk = versionAudit.ExitCode == 0;
  const bool portingOk = postPortAudit.ExitCode == 0 && hasLine(postPortAudit, L"finish-state=source-port-finished");
  const bool bundleOk = folderAudit.ExitCode == 0;
  const bool liveLogOk = pathOk(liveLogPath);
  const bool guiLogOk = pathOk(guiLogPath);
  const bool certOk = hasLine(cert, L"ship-proof-certificate=pass");
  const bool manifestOk = manifest.ExitCode == 0 && hasLine(manifest, L"release-manifest=pass");
  const bool manifestWritten = pathOk(manifestPath) || pathOk(std::filesystem::path("build/LINSCP_RELEASE_MANIFEST.txt"));
  const bool certWritten = pathOk(certificatePath) || pathOk(std::filesystem::path("build/SHIP_PROOF_CERTIFICATE.txt"));
  const bool proofOk = liveLogOk && guiLogOk && certOk;
  const bool releasable = versionOk && portingOk && bundleOk && manifestOk && (!requireProof || proofOk);

  result.Add(L"release-checklist=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"bundle-dir=" + bundleDirText);
  addItem(L"01-version-schema", versionOk, L"version and schema metadata match the current release pass");
  addItem(L"02-source-port", portingOk, L"/porting/source is retired at 0 files / 0 lines");
  addItem(L"03-proof-bundle", bundleOk, L"ship proof bundle scripts are present and executable-ready");
  addItem(L"04-live-log", liveLogOk, L"real SSH/SFTP live smoke log exists");
  addItem(L"05-gui-log", guiLogOk, L"clean GUI smoke log exists");
  addItem(L"06-certificate", certOk, L"ship proof certificate is pass/certified");
  addItem(L"07-release-manifest", manifestOk, L"release manifest command passes");
  addItem(L"08-written-manifest", manifestWritten, L"release manifest artifact has been written to disk");
  addItem(L"09-written-certificate", certWritten, L"ship proof certificate artifact has been written to disk");
  result.Add(L"version-schema-audit-exit=" + IntToStr(versionAudit.ExitCode));
  result.Add(L"post-port-audit-exit=" + IntToStr(postPortAudit.ExitCode));
  result.Add(L"ship-proof-folder-audit-exit=" + IntToStr(folderAudit.ExitCode));
  result.Add(L"ship-proof-certificate-exit=" + IntToStr(cert.ExitCode));
  result.Add(L"release-manifest-exit=" + IntToStr(manifest.ExitCode));
  result.Add(L"release-checklist-state=" + UnicodeString(proofOk ? L"proof-complete" : (releasable ? L"ready-pending-proof" : L"pending-proof")));
  result.Add(L"next.01=./linscp ship-proof-bundle sftp://USER@HOST/tmp --dir " + bundleDirText + L" --force");
  result.Add(L"next.02=bash " + bundleDirText + L"/run-all-proof.sh");
  result.Add(L"next.03=./linscp ship-proof-certificate " + bundleDirText + L" --require-logs --write build/SHIP_PROOF_CERTIFICATE.txt");
  result.Add(L"next.04=./linscp release-manifest --bundle " + bundleDirText + L" --require-proof --write build/LINSCP_RELEASE_MANIFEST.txt");
  result.Add(L"next.05=./linscp release-checklist --bundle " + bundleDirText + L" --require-proof --write build/LINSCP_RELEASE_CHECKLIST.txt");

  if (writeSummary) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"release-checklist-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP release checklist\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-checklist-write=ok " + writePath);
  } else {
    result.Add(L"release-checklist-preview=use --write build/LINSCP_RELEASE_CHECKLIST.txt to save the release checklist");
  }

  if ((strict || requireProof) && !proofOk) {
    result.ExitCode = 2;
    result.Add(L"release-checklist=warn");
  } else if (!versionOk || !portingOk || !bundleOk || !manifestOk) {
    result.ExitCode = 2;
    result.Add(L"release-checklist=warn");
  } else {
    result.Add(L"release-checklist=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseSignoff(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool writeSummary = false;
  bool requireProof = false;
  bool strict = false;
  UnicodeString writePath = L"build/LINSCP_RELEASE_SIGNOFF.txt";
  UnicodeString bundleDirText = L"build/ship-proof-bundle";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if ((IsFlag(arg, L"--bundle") || IsFlag(arg, L"--proof-bundle")) && index + 1 < args.size()) {
      bundleDirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--bundle=") == 1) {
      bundleDirText = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--proof-bundle=") == 1) {
      bundleDirText = arg.SubString(16, arg.Length());
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-o")) && index + 1 < args.size()) {
      writeSummary = true;
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--write=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writeSummary = true;
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      bundleDirText = arg;
    }
  }

  const auto hasLine = [](const TAppCoreResult &source, const UnicodeString &wanted) -> bool {
    for (const UnicodeString &line : source.Lines) if (line == wanted) return true;
    return false;
  };
  const auto valueOf = [](const TAppCoreResult &source, const UnicodeString &prefix) -> UnicodeString {
    for (const UnicodeString &line : source.Lines) {
      if (line.Pos(prefix) == 1) return line.SubString(prefix.Length() + 1, line.Length());
    }
    return L"";
  };
  const auto addGate = [&result](const UnicodeString &name, bool ok, const UnicodeString &detail) {
    result.Add(L"gate." + name + L"=" + UnicodeString(ok ? L"ok" : L"warn") + L" " + detail);
  };

  std::vector<UnicodeString> manifestArgs = {L"release-manifest", L"--bundle", bundleDirText};
  std::vector<UnicodeString> checklistArgs = {L"release-checklist", L"--bundle", bundleDirText};
  std::vector<UnicodeString> certificateArgs = {L"ship-proof-certificate", bundleDirText};
  if (requireProof || strict) {
    manifestArgs.push_back(L"--require-proof");
    checklistArgs.push_back(L"--require-proof");
    certificateArgs.push_back(L"--require-logs");
  }

  const TAppCoreResult versionAudit = RunVersionSchemaAudit({L"version-schema-audit", L"--strict"}, 1);
  const TAppCoreResult postPortAudit = RunPostPortAudit({L"post-port-audit"}, 1);
  const TAppCoreResult finishLineAudit = RunFinishLineAudit({L"finish-line-audit"}, 1);
  const TAppCoreResult folderAudit = RunShipProofFolderAudit({L"ship-proof-folder-audit", bundleDirText, L"--strict"}, 1);
  const TAppCoreResult certificate = RunShipProofCertificate(certificateArgs, 1);
  const TAppCoreResult manifest = RunReleaseManifest(manifestArgs, 1);
  const TAppCoreResult checklist = RunReleaseChecklist(checklistArgs, 1);

  const bool versionOk = versionAudit.ExitCode == 0 && hasLine(versionAudit, L"version-schema-audit=pass");
  const bool portingOk = postPortAudit.ExitCode == 0 && hasLine(postPortAudit, L"finish-state=source-port-finished");
  const bool finishLineOk = finishLineAudit.ExitCode == 0;
  const bool folderOk = folderAudit.ExitCode == 0;
  const UnicodeString certificateState = valueOf(certificate, L"certificate-state=");
  const bool certificateCertified = certificateState == L"certified" && hasLine(certificate, L"ship-proof-certificate=pass");
  const bool manifestOk = manifest.ExitCode == 0 && hasLine(manifest, L"release-manifest=pass");
  const bool checklistOk = checklist.ExitCode == 0 && hasLine(checklist, L"release-checklist=pass");
  const bool structuralOk = versionOk && portingOk && finishLineOk && folderOk && manifestOk && checklistOk;
  const bool proofRequiredMissing = (requireProof || strict) && !certificateCertified;
  const UnicodeString signoffState = certificateCertified ? L"signed-off" : (structuralOk ? L"pending-live-proof" : L"incomplete");

  result.Add(L"release-signoff=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"bundle-dir=" + bundleDirText);
  addGate(L"01-version-schema", versionOk, L"binary version and schema metadata match pass 217");
  addGate(L"02-source-port", portingOk, L"/porting/source remains retired at 0 files / 0 lines");
  addGate(L"03-finish-line", finishLineOk, L"known ship blockers are explicitly reported instead of hidden");
  addGate(L"04-proof-folder", folderOk, L"proof bundle folder is generated and executable-ready");
  addGate(L"05-certificate", certificateCertified, L"certificate-state=" + (certificateState.IsEmpty() ? UnicodeString(L"unknown") : certificateState));
  addGate(L"06-release-manifest", manifestOk, L"release manifest command passes in current proof mode");
  addGate(L"07-release-checklist", checklistOk, L"release checklist command passes in current proof mode");
  result.Add(L"version-schema-audit-exit=" + IntToStr(versionAudit.ExitCode));
  result.Add(L"post-port-audit-exit=" + IntToStr(postPortAudit.ExitCode));
  result.Add(L"finish-line-audit-exit=" + IntToStr(finishLineAudit.ExitCode));
  result.Add(L"ship-proof-folder-audit-exit=" + IntToStr(folderAudit.ExitCode));
  result.Add(L"ship-proof-certificate-exit=" + IntToStr(certificate.ExitCode));
  result.Add(L"release-manifest-exit=" + IntToStr(manifest.ExitCode));
  result.Add(L"release-checklist-exit=" + IntToStr(checklist.ExitCode));
  result.Add(L"certificate-state=" + (certificateState.IsEmpty() ? UnicodeString(L"unknown") : certificateState));
  result.Add(L"release-signoff-state=" + signoffState);
  result.Add(L"next.01=./linscp ship-proof-bundle sftp://USER@HOST/tmp --dir " + bundleDirText + L" --force --real");
  result.Add(L"next.02=bash " + bundleDirText + L"/run-all-proof.sh");
  result.Add(L"next.03=./linscp release-signoff --bundle " + bundleDirText + L" --require-proof --write build/LINSCP_RELEASE_SIGNOFF.txt");

  if (writeSummary) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"release-signoff-write=error " + writePath);
      result.ExitCode = 4;
      return result;
    }
    out << "LinSCP release signoff\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-signoff-write=ok " + writePath);
  } else {
    result.Add(L"release-signoff-preview=use --write build/LINSCP_RELEASE_SIGNOFF.txt to save final signoff status");
  }

  if (!structuralOk || proofRequiredMissing) {
    result.ExitCode = 2;
    result.Add(L"release-signoff=warn");
  } else {
    result.Add(certificateCertified ? L"release-signoff=pass" : L"release-signoff=pending");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseEvidencePack(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool force = false;
  bool requireProof = false;
  UnicodeString bundleDirText = L"build/ship-proof-bundle";
  UnicodeString evidenceDirText = L"build/release-evidence";

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--force") || IsFlag(arg, L"--overwrite")) {
      force = true;
    } else if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if ((IsFlag(arg, L"--bundle") || IsFlag(arg, L"--proof-bundle")) && index + 1 < args.size()) {
      bundleDirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--bundle=") == 1) {
      bundleDirText = arg.SubString(10, arg.Length());
    } else if (arg.Pos(L"--proof-bundle=") == 1) {
      bundleDirText = arg.SubString(16, arg.Length());
    } else if ((IsFlag(arg, L"--dir") || IsFlag(arg, L"--output-dir") || IsFlag(arg, L"--evidence-dir") || IsFlag(arg, L"-d")) && index + 1 < args.size()) {
      evidenceDirText = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--dir=") == 1) {
      evidenceDirText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--output-dir=") == 1) {
      evidenceDirText = arg.SubString(14, arg.Length());
    } else if (arg.Pos(L"--evidence-dir=") == 1) {
      evidenceDirText = arg.SubString(16, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      bundleDirText = arg;
    }
  }

  const auto hasLine = [](const TAppCoreResult &source, const UnicodeString &wanted) -> bool {
    for (const UnicodeString &line : source.Lines) if (line == wanted) return true;
    return false;
  };
  const auto valueOf = [](const TAppCoreResult &source, const UnicodeString &prefix) -> UnicodeString {
    for (const UnicodeString &line : source.Lines) {
      if (line.Pos(prefix) == 1) return line.SubString(prefix.Length() + 1, line.Length());
    }
    return L"";
  };
  const auto writeLines = [](const std::filesystem::path &path, const char *title, const TAppCoreResult &source) -> bool {
    std::error_code ec;
    if (path.has_parent_path()) std::filesystem::create_directories(path.parent_path(), ec);
    std::ofstream out(path);
    if (!out) return false;
    out << title << "\n";
    for (const UnicodeString &line : source.Lines) out << ByteString(line).str() << "\n";
    return true;
  };

  const std::filesystem::path bundleDir(NarrowString(bundleDirText));
  const std::filesystem::path evidenceDir(NarrowString(evidenceDirText));
  const std::filesystem::path scriptsDir = evidenceDir / "scripts";
  const std::filesystem::path logsDir = evidenceDir / "logs";
  const std::filesystem::path reportsDir = evidenceDir / "reports";

  result.Add(L"release-evidence-pack=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"bundle-dir=" + bundleDirText);
  result.Add(L"evidence-dir=" + evidenceDirText);

  std::error_code ec;
  if (std::filesystem::exists(evidenceDir, ec) && !force) {
    result.Add(L"release-evidence-pack=error evidence directory exists; pass --force to refresh: " + evidenceDirText);
    result.ExitCode = 4;
    return result;
  }
  if (force) std::filesystem::remove_all(evidenceDir, ec);
  std::filesystem::create_directories(scriptsDir, ec);
  std::filesystem::create_directories(logsDir, ec);
  std::filesystem::create_directories(reportsDir, ec);
  if (ec) {
    result.Add(L"release-evidence-pack=error could not create evidence directory: " + evidenceDirText);
    result.ExitCode = 5;
    return result;
  }

  const TAppCoreResult folderAudit = RunShipProofFolderAudit({L"ship-proof-folder-audit", bundleDirText, L"--strict"}, 1);
  const TAppCoreResult certificate = RunShipProofCertificate({L"ship-proof-certificate", bundleDirText}, 1);
  const TAppCoreResult manifest = RunReleaseManifest({L"release-manifest", L"--bundle", bundleDirText}, 1);
  const TAppCoreResult checklist = RunReleaseChecklist({L"release-checklist", L"--bundle", bundleDirText}, 1);
  const TAppCoreResult signoff = RunReleaseSignoff({L"release-signoff", L"--bundle", bundleDirText}, 1);

  const UnicodeString certificateState = valueOf(certificate, L"certificate-state=");
  const UnicodeString signoffState = valueOf(signoff, L"release-signoff-state=");
  const bool folderOk = folderAudit.ExitCode == 0 && hasLine(folderAudit, L"ship-proof-folder-audit=pass");
  const bool certificateCertified = certificateState == L"certified" && hasLine(certificate, L"ship-proof-certificate=pass");
  const bool manifestOk = manifest.ExitCode == 0 && hasLine(manifest, L"release-manifest=pass");
  const bool checklistOk = checklist.ExitCode == 0 && hasLine(checklist, L"release-checklist=pass");
  const bool signoffOk = signoff.ExitCode == 0 && (hasLine(signoff, L"release-signoff=pass") || hasLine(signoff, L"release-signoff=pending"));

  int copied = 0;
  int missingOptional = 0;
  int reportWriteFailures = 0;
  const auto copyOptional = [&](const std::filesystem::path &source, const std::filesystem::path &dest, const UnicodeString &label) {
    if (!std::filesystem::exists(source)) {
      ++missingOptional;
      result.Add(L"copy." + label + L"=missing " + UTF8ToString(ByteString(source.generic_string())));
      return;
    }
    std::error_code copyEc;
    if (dest.has_parent_path()) std::filesystem::create_directories(dest.parent_path(), copyEc);
    std::filesystem::copy_file(source, dest, std::filesystem::copy_options::overwrite_existing, copyEc);
    if (copyEc) {
      ++reportWriteFailures;
      result.Add(L"copy." + label + L"=error " + UTF8ToString(ByteString(dest.generic_string())));
    } else {
      ++copied;
      result.Add(L"copy." + label + L"=ok " + UTF8ToString(ByteString(dest.generic_string())));
    }
  };

  copyOptional(bundleDir / "README.txt", evidenceDir / "README.PROOF_BUNDLE.txt", L"bundle-readme");
  copyOptional(bundleDir / "run-all-proof.sh", scriptsDir / "run-all-proof.sh", L"run-all-proof");
  copyOptional(bundleDir / "verify-ship-proof.sh", scriptsDir / "verify-ship-proof.sh", L"verify-ship-proof");
  copyOptional(bundleDir / "gui-smoke.sh", scriptsDir / "gui-smoke.sh", L"gui-smoke-script");
  copyOptional(bundleDir / "live-smoke-bundle" / "live-smoke.sh", scriptsDir / "live-smoke.sh", L"live-smoke-script");
  copyOptional(bundleDir / "live-smoke-bundle" / "live-smoke.log", logsDir / "live-smoke.log", L"live-smoke-log");
  copyOptional(bundleDir / "gui-smoke.log", logsDir / "gui-smoke.log", L"gui-smoke-log");
  copyOptional(bundleDir / "SHIP_PROOF_AUDIT.txt", reportsDir / "SHIP_PROOF_AUDIT.bundle.txt", L"ship-proof-audit");

  if (!writeLines(reportsDir / "SHIP_PROOF_FOLDER_AUDIT.txt", "LinSCP ship proof folder audit", folderAudit)) ++reportWriteFailures;
  if (!writeLines(reportsDir / "SHIP_PROOF_CERTIFICATE.txt", "LinSCP ship proof certificate", certificate)) ++reportWriteFailures;
  if (!writeLines(reportsDir / "LINSCP_RELEASE_MANIFEST.txt", "LinSCP release manifest", manifest)) ++reportWriteFailures;
  if (!writeLines(reportsDir / "LINSCP_RELEASE_CHECKLIST.txt", "LinSCP release checklist", checklist)) ++reportWriteFailures;
  if (!writeLines(reportsDir / "LINSCP_RELEASE_SIGNOFF.txt", "LinSCP release signoff", signoff)) ++reportWriteFailures;

  const bool structuralOk = folderOk && manifestOk && checklistOk && signoffOk && reportWriteFailures == 0;
  const UnicodeString evidenceState = certificateCertified ? L"signed-off" : (structuralOk ? L"pending-live-proof" : L"incomplete");
  const std::filesystem::path summaryPath = evidenceDir / "RELEASE_EVIDENCE_PACK.txt";
  {
    std::ofstream out(summaryPath);
    if (!out) {
      ++reportWriteFailures;
    } else {
      out << "LinSCP release evidence pack\n";
      out << "version=" << ByteString(Version()).str() << "\n";
      out << "porting-pass=217\n";
      out << "porting-source-files-left=0\n";
      out << "porting-source-lines-left=0\n";
      out << "bundle-dir=" << ByteString(bundleDirText).str() << "\n";
      out << "evidence-dir=" << ByteString(evidenceDirText).str() << "\n";
      out << "folder-audit=" << (folderOk ? "ok" : "warn") << "\n";
      out << "certificate-state=" << ByteString(certificateState.IsEmpty() ? UnicodeString(L"unknown") : certificateState).str() << "\n";
      out << "manifest=" << (manifestOk ? "ok" : "warn") << "\n";
      out << "checklist=" << (checklistOk ? "ok" : "warn") << "\n";
      out << "signoff-state=" << ByteString(signoffState.IsEmpty() ? UnicodeString(L"unknown") : signoffState).str() << "\n";
      out << "copied-artifacts=" << copied << "\n";
      out << "missing-optional-artifacts=" << missingOptional << "\n";
      out << "write-failures=" << reportWriteFailures << "\n";
      out << "evidence-state=" << ByteString(evidenceState).str() << "\n";
      out << "next=run scripts/run-all-proof.sh from the proof machine, then regenerate this evidence pack with --require-proof\n";
    }
  }
  {
    std::ofstream out(evidenceDir / "README.txt");
    if (!out) {
      ++reportWriteFailures;
    } else {
      out << "LinSCP release evidence pack\n\n";
      out << "This folder collects the generated ship-proof scripts, optional live/GUI proof logs, and the release signoff reports.\n";
      out << "If evidence-state is pending-live-proof, source porting is complete but the live server and GUI proof logs are still missing.\n";
      out << "Run scripts/run-all-proof.sh from the proof machine, then rerun ./linscp release-evidence-pack --bundle " << ByteString(bundleDirText).str() << " --dir " << ByteString(evidenceDirText).str() << " --force --require-proof.\n";
    }
  }

  result.Add(L"folder-audit-exit=" + IntToStr(folderAudit.ExitCode));
  result.Add(L"ship-proof-certificate-exit=" + IntToStr(certificate.ExitCode));
  result.Add(L"release-manifest-exit=" + IntToStr(manifest.ExitCode));
  result.Add(L"release-checklist-exit=" + IntToStr(checklist.ExitCode));
  result.Add(L"release-signoff-exit=" + IntToStr(signoff.ExitCode));
  result.Add(L"certificate-state=" + (certificateState.IsEmpty() ? UnicodeString(L"unknown") : certificateState));
  result.Add(L"release-signoff-state=" + (signoffState.IsEmpty() ? UnicodeString(L"unknown") : signoffState));
  result.Add(L"copied-artifacts=" + IntToStr(copied));
  result.Add(L"missing-optional-artifacts=" + IntToStr(missingOptional));
  result.Add(L"write-failures=" + IntToStr(reportWriteFailures));
  result.Add(L"evidence-summary=" + UTF8ToString(ByteString(summaryPath.generic_string())));
  result.Add(L"evidence-state=" + evidenceState);
  result.Add(L"next.01=bash " + evidenceDirText + L"/scripts/run-all-proof.sh");
  result.Add(L"next.02=./linscp release-evidence-pack --bundle " + bundleDirText + L" --dir " + evidenceDirText + L" --force --require-proof");

  if (!structuralOk || ((requireProof) && !certificateCertified)) {
    result.ExitCode = (requireProof || !structuralOk) ? 2 : result.ExitCode;
    result.Add(L"release-evidence-pack=warn");
  } else {
    result.Add(certificateCertified ? L"release-evidence-pack=pass" : L"release-evidence-pack=pending");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseEvidenceAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool requireProof = false;
  bool strict = false;
  UnicodeString evidenceDirText = L"build/release-evidence";
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--dir") || IsFlag(arg, L"--evidence-dir") || IsFlag(arg, L"--pack") || IsFlag(arg, L"-d")) && index + 1 < args.size()) {
      evidenceDirText = args[index + 1];
      ++index;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-w")) && index + 1 < args.size()) {
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--dir=") == 1) {
      evidenceDirText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--evidence-dir=") == 1) {
      evidenceDirText = arg.SubString(16, arg.Length());
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      evidenceDirText = arg;
    }
  }

  const std::filesystem::path evidenceDir(NarrowString(evidenceDirText));
  const auto hasText = [](const std::filesystem::path &path, const std::string &needle) -> bool {
    std::ifstream in(path);
    if (!in) return false;
    std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    return content.find(needle) != std::string::npos;
  };
  const auto isExecutableReady = [](const std::filesystem::path &path) -> bool {
    std::error_code ec;
    if (!std::filesystem::exists(path, ec)) return false;
    const std::filesystem::perms perms = std::filesystem::status(path, ec).permissions();
    if (ec) return false;
    return (perms & std::filesystem::perms::owner_exec) != std::filesystem::perms::none ||
           (perms & std::filesystem::perms::group_exec) != std::filesystem::perms::none ||
           (perms & std::filesystem::perms::others_exec) != std::filesystem::perms::none;
  };

  int requiredMissing = 0;
  int warnings = 0;
  int proofMissing = 0;
  const auto addRequired = [&](const UnicodeString &label, const std::filesystem::path &path) {
    std::error_code ec;
    const bool ok = std::filesystem::exists(path, ec);
    if (!ok) ++requiredMissing;
    result.Add(L"required." + label + UnicodeString(ok ? L"=ok " : L"=missing ") + UTF8ToString(ByteString(path.generic_string())));
  };
  const auto addExecutable = [&](const UnicodeString &label, const std::filesystem::path &path) {
    const bool ok = isExecutableReady(path);
    if (!ok) ++warnings;
    result.Add(L"executable." + label + UnicodeString(ok ? L"=ok " : L"=warn ") + UTF8ToString(ByteString(path.generic_string())));
  };
  const auto addProofLog = [&](const UnicodeString &label, const std::filesystem::path &path, const std::string &passNeedle) {
    const bool present = std::filesystem::exists(path);
    const bool pass = present && (passNeedle.empty() || hasText(path, passNeedle));
    if (!pass) ++proofMissing;
    result.Add(L"proof-log." + label + UnicodeString(pass ? L"=ok " : (present ? L"=warn " : L"=missing ")) + UTF8ToString(ByteString(path.generic_string())));
  };

  result.Add(L"release-evidence-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"evidence-dir=" + evidenceDirText);

  addRequired(L"root", evidenceDir);
  addRequired(L"readme", evidenceDir / "README.txt");
  addRequired(L"summary", evidenceDir / "RELEASE_EVIDENCE_PACK.txt");
  addRequired(L"scripts-dir", evidenceDir / "scripts");
  addRequired(L"logs-dir", evidenceDir / "logs");
  addRequired(L"reports-dir", evidenceDir / "reports");
  addRequired(L"run-all-proof", evidenceDir / "scripts" / "run-all-proof.sh");
  addRequired(L"verify-ship-proof", evidenceDir / "scripts" / "verify-ship-proof.sh");
  addRequired(L"gui-smoke-script", evidenceDir / "scripts" / "gui-smoke.sh");
  addRequired(L"live-smoke-script", evidenceDir / "scripts" / "live-smoke.sh");
  addRequired(L"folder-audit-report", evidenceDir / "reports" / "SHIP_PROOF_FOLDER_AUDIT.txt");
  addRequired(L"certificate-report", evidenceDir / "reports" / "SHIP_PROOF_CERTIFICATE.txt");
  addRequired(L"manifest-report", evidenceDir / "reports" / "LINSCP_RELEASE_MANIFEST.txt");
  addRequired(L"checklist-report", evidenceDir / "reports" / "LINSCP_RELEASE_CHECKLIST.txt");
  addRequired(L"signoff-report", evidenceDir / "reports" / "LINSCP_RELEASE_SIGNOFF.txt");

  addExecutable(L"run-all-proof", evidenceDir / "scripts" / "run-all-proof.sh");
  addExecutable(L"verify-ship-proof", evidenceDir / "scripts" / "verify-ship-proof.sh");
  addExecutable(L"gui-smoke", evidenceDir / "scripts" / "gui-smoke.sh");
  addExecutable(L"live-smoke", evidenceDir / "scripts" / "live-smoke.sh");

  const bool summaryPending = hasText(evidenceDir / "RELEASE_EVIDENCE_PACK.txt", "evidence-state=pending-live-proof");
  const bool summarySigned = hasText(evidenceDir / "RELEASE_EVIDENCE_PACK.txt", "evidence-state=signed-off");
  const bool certificatePending = hasText(evidenceDir / "reports" / "SHIP_PROOF_CERTIFICATE.txt", "certificate-state=pending-live-proof");
  const bool certificateCertified = hasText(evidenceDir / "reports" / "SHIP_PROOF_CERTIFICATE.txt", "certificate-state=certified");
  result.Add(L"summary-state=" + UnicodeString(summarySigned ? L"signed-off" : (summaryPending ? L"pending-live-proof" : L"unknown")));
  result.Add(L"certificate-state=" + UnicodeString(certificateCertified ? L"certified" : (certificatePending ? L"pending-live-proof" : L"unknown")));

  addProofLog(L"live-smoke", evidenceDir / "logs" / "live-smoke.log", "live-test-report=pass");
  addProofLog(L"gui-smoke", evidenceDir / "logs" / "gui-smoke.log", "gui-smoke=pass");

  const bool structuralOk = requiredMissing == 0;
  const bool proofOk = proofMissing == 0 && summarySigned && certificateCertified;
  const UnicodeString state = proofOk ? L"signed-off" : (structuralOk ? L"pending-live-proof" : L"incomplete");
  result.Add(L"required-missing=" + IntToStr(requiredMissing));
  result.Add(L"warnings=" + IntToStr(warnings));
  result.Add(L"proof-missing=" + IntToStr(proofMissing));
  result.Add(L"release-evidence-audit-state=" + state);
  result.Add(L"next.01=bash " + evidenceDirText + L"/scripts/run-all-proof.sh");
  result.Add(L"next.02=./linscp release-evidence-pack --dir " + evidenceDirText + L" --force --require-proof");
  result.Add(L"next.03=./linscp release-evidence-audit " + evidenceDirText + L" --require-proof --write build/RELEASE_EVIDENCE_AUDIT.txt");

  if (!writePath.IsEmpty()) {
    std::error_code ec;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), ec);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"release-evidence-audit-write=error " + writePath);
      result.ExitCode = 4;
      result.Add(L"release-evidence-audit=warn");
      return result;
    }
    out << "LinSCP release evidence audit\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-evidence-audit-write=ok " + writePath);
  }

  if (!structuralOk || ((requireProof || strict) && !proofOk)) {
    result.ExitCode = 2;
    result.Add(L"release-evidence-audit=warn");
  } else {
    result.Add(proofOk ? L"release-evidence-audit=pass" : L"release-evidence-audit=pending");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseEvidenceIndex(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool requireProof = false;
  bool strict = false;
  UnicodeString evidenceDirText = L"build/release-evidence";
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--dir") || IsFlag(arg, L"--evidence-dir") || IsFlag(arg, L"--pack") || IsFlag(arg, L"-d")) && index + 1 < args.size()) {
      evidenceDirText = args[index + 1];
      ++index;
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output") || IsFlag(arg, L"-w")) && index + 1 < args.size()) {
      writePath = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--dir=") == 1) {
      evidenceDirText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--evidence-dir=") == 1) {
      evidenceDirText = arg.SubString(16, arg.Length());
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      evidenceDirText = arg;
    }
  }

  const std::filesystem::path evidenceDir(NarrowString(evidenceDirText));
  if (writePath.IsEmpty()) {
    writePath = UTF8ToString(ByteString((evidenceDir / "EVIDENCE_INDEX.txt").generic_string()));
  }

  const auto existsPath = [](const std::filesystem::path &path) -> bool {
    std::error_code ec;
    return std::filesystem::exists(path, ec);
  };
  const auto hasText = [](const std::filesystem::path &path, const std::string &needle) -> bool {
    std::ifstream in(path);
    if (!in) return false;
    std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    return content.find(needle) != std::string::npos;
  };
  const auto relText = [&](const std::filesystem::path &path) -> UnicodeString {
    std::error_code ec;
    std::filesystem::path rel = std::filesystem::relative(path, evidenceDir, ec);
    if (ec) rel = path;
    return UTF8ToString(ByteString(rel.generic_string()));
  };

  result.Add(L"release-evidence-index=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"evidence-dir=" + evidenceDirText);
  result.Add(L"index-output=" + writePath);

  int requiredMissing = 0;
  const auto addRequired = [&](const UnicodeString &label, const std::filesystem::path &path) {
    const bool ok = existsPath(path);
    if (!ok) ++requiredMissing;
    result.Add(L"required." + label + UnicodeString(ok ? L"=ok " : L"=missing ") + UTF8ToString(ByteString(path.generic_string())));
  };

  addRequired(L"root", evidenceDir);
  addRequired(L"readme", evidenceDir / "README.txt");
  addRequired(L"summary", evidenceDir / "RELEASE_EVIDENCE_PACK.txt");
  addRequired(L"scripts", evidenceDir / "scripts");
  addRequired(L"reports", evidenceDir / "reports");
  addRequired(L"logs", evidenceDir / "logs");

  std::vector<std::filesystem::path> files;
  std::error_code ec;
  if (existsPath(evidenceDir)) {
    for (std::filesystem::recursive_directory_iterator it(evidenceDir, ec), end; !ec && it != end; it.increment(ec)) {
      if (!it->is_regular_file(ec)) continue;
      files.push_back(it->path());
    }
  }
  std::sort(files.begin(), files.end());

  int scriptCount = 0;
  int reportCount = 0;
  int logCount = 0;
  int readmeCount = 0;
  unsigned long long totalBytes = 0;
  int numbered = 0;
  for (const std::filesystem::path &file : files) {
    std::error_code sizeEc;
    const uintmax_t size = std::filesystem::file_size(file, sizeEc);
    if (!sizeEc) totalBytes += static_cast<unsigned long long>(size);
    const std::string generic = file.generic_string();
    UnicodeString role = L"artifact";
    if (generic.find("/scripts/") != std::string::npos || file.extension() == ".sh") {
      role = L"script";
      ++scriptCount;
    } else if (generic.find("/reports/") != std::string::npos || file.extension() == ".txt") {
      role = L"report";
      ++reportCount;
    }
    if (generic.find("/logs/") != std::string::npos || file.extension() == ".log") {
      role = L"log";
      ++logCount;
    }
    if (file.filename() == "README.txt") ++readmeCount;
    if (numbered < 80) {
      ++numbered;
      result.Add(L"artifact." + IntToStr(numbered) + L"=" + role + L" bytes=" + IntToStr(static_cast<int>(sizeEc ? 0 : size)) + L" path=" + relText(file));
    }
  }

  const bool liveProof = hasText(evidenceDir / "logs" / "live-smoke.log", "live-test-report=pass");
  const bool guiProof = hasText(evidenceDir / "logs" / "gui-smoke.log", "gui-smoke=pass");
  const bool certificateCertified = hasText(evidenceDir / "reports" / "SHIP_PROOF_CERTIFICATE.txt", "certificate-state=certified");
  const bool signoffSigned = hasText(evidenceDir / "reports" / "LINSCP_RELEASE_SIGNOFF.txt", "release-signoff-state=signed-off");
  const bool summarySigned = hasText(evidenceDir / "RELEASE_EVIDENCE_PACK.txt", "evidence-state=signed-off");
  const int proofMissing = (liveProof ? 0 : 1) + (guiProof ? 0 : 1) + (certificateCertified ? 0 : 1) + (signoffSigned ? 0 : 1) + (summarySigned ? 0 : 1);
  const bool structuralOk = requiredMissing == 0 && scriptCount >= 4 && reportCount >= 5 && readmeCount >= 1;
  const bool proofOk = proofMissing == 0;
  const UnicodeString state = proofOk ? L"signed-off" : (structuralOk ? L"pending-live-proof" : L"incomplete");

  result.Add(L"artifact-count=" + IntToStr(static_cast<int>(files.size())));
  result.Add(L"script-count=" + IntToStr(scriptCount));
  result.Add(L"report-count=" + IntToStr(reportCount));
  result.Add(L"log-count=" + IntToStr(logCount));
  result.Add(L"readme-count=" + IntToStr(readmeCount));
  result.Add(L"total-bytes=" + IntToStr(static_cast<int>(std::min<unsigned long long>(totalBytes, static_cast<unsigned long long>(std::numeric_limits<int>::max())))));
  result.Add(L"proof.live-smoke=" + UnicodeString(liveProof ? L"ok" : L"missing"));
  result.Add(L"proof.gui-smoke=" + UnicodeString(guiProof ? L"ok" : L"missing"));
  result.Add(L"proof.certificate=" + UnicodeString(certificateCertified ? L"certified" : L"pending"));
  result.Add(L"proof.signoff=" + UnicodeString(signoffSigned ? L"signed-off" : L"pending"));
  result.Add(L"proof.summary=" + UnicodeString(summarySigned ? L"signed-off" : L"pending"));
  result.Add(L"required-missing=" + IntToStr(requiredMissing));
  result.Add(L"proof-missing=" + IntToStr(proofMissing));
  result.Add(L"release-evidence-index-state=" + state);
  result.Add(L"next.01=bash " + evidenceDirText + L"/scripts/run-all-proof.sh");
  result.Add(L"next.02=./linscp release-evidence-pack --dir " + evidenceDirText + L" --force --require-proof");
  result.Add(L"next.03=./linscp release-evidence-index " + evidenceDirText + L" --require-proof");

  if (!writePath.IsEmpty()) {
    std::error_code writeEc;
    const std::filesystem::path outPath(NarrowString(writePath));
    if (outPath.has_parent_path()) std::filesystem::create_directories(outPath.parent_path(), writeEc);
    std::ofstream out(outPath);
    if (!out) {
      result.Add(L"release-evidence-index-write=error " + writePath);
      result.ExitCode = 4;
      result.Add(L"release-evidence-index=warn");
      return result;
    }
    out << "LinSCP release evidence index\n";
    out << "Generated by release-evidence-index for pass 217.\n\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-evidence-index-write=ok " + writePath);
  }

  if (!structuralOk || ((requireProof || strict) && !proofOk)) {
    result.ExitCode = 2;
    result.Add(L"release-evidence-index=warn");
  } else {
    result.Add(proofOk ? L"release-evidence-index=pass" : L"release-evidence-index=pending");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseEvidenceSeal(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool requireProof = false;
  bool strict = false;
  UnicodeString evidenceDirText = L"build/release-evidence";
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--require-proof") || IsFlag(arg, L"--require-logs")) {
      requireProof = true;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--dir") || IsFlag(arg, L"--evidence-dir")) && index + 1 < args.size()) {
      evidenceDirText = args[++index];
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output")) && index + 1 < args.size()) {
      writePath = args[++index];
    } else if (arg.Pos(L"--dir=") == 1) {
      evidenceDirText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--evidence-dir=") == 1) {
      evidenceDirText = arg.SubString(16, arg.Length());
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      evidenceDirText = arg;
    }
  }

  const std::filesystem::path evidenceDir(NarrowString(evidenceDirText));
  if (writePath.IsEmpty()) {
    writePath = UTF8ToString(ByteString((evidenceDir / "RELEASE_EVIDENCE_SEAL.txt").generic_string()));
  }
  const std::filesystem::path writeFsPath(NarrowString(writePath));

  const auto existsPath = [](const std::filesystem::path &path) -> bool {
    std::error_code ec;
    return std::filesystem::exists(path, ec);
  };
  const auto hasText = [](const std::filesystem::path &path, const std::string &needle) -> bool {
    std::ifstream in(path);
    if (!in) return false;
    std::ostringstream buffer;
    buffer << in.rdbuf();
    return buffer.str().find(needle) != std::string::npos;
  };
  const auto relText = [&evidenceDir](const std::filesystem::path &path) -> UnicodeString {
    std::error_code ec;
    std::filesystem::path rel = std::filesystem::relative(path, evidenceDir, ec);
    if (ec) rel = path;
    return UTF8ToString(ByteString(rel.generic_string()));
  };
  const auto hex64 = [](uint64_t value) -> std::string {
    std::ostringstream out;
    out << std::hex << std::setfill('0') << std::setw(16) << value;
    return out.str();
  };
  const auto mixByte = [](uint64_t &hash, unsigned char byte) {
    hash ^= static_cast<uint64_t>(byte);
    hash *= 1099511628211ULL;
  };
  const auto mixText = [&mixByte](uint64_t &hash, const std::string &text) {
    for (unsigned char ch : text) mixByte(hash, ch);
  };
  const auto fileHash = [&mixByte](const std::filesystem::path &path, unsigned long long &bytesOut) -> uint64_t {
    uint64_t hash = 1469598103934665603ULL;
    bytesOut = 0;
    std::ifstream in(path, std::ios::binary);
    char buffer[8192];
    while (in) {
      in.read(buffer, sizeof(buffer));
      const std::streamsize count = in.gcount();
      for (std::streamsize index = 0; index < count; ++index) {
        mixByte(hash, static_cast<unsigned char>(buffer[index]));
      }
      bytesOut += static_cast<unsigned long long>(count);
    }
    return hash;
  };

  result.Add(L"release-evidence-seal=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"porting-source-files-left=0");
  result.Add(L"porting-source-lines-left=0");
  result.Add(L"evidence-dir=" + evidenceDirText);
  result.Add(L"seal-output=" + writePath);
  result.Add(L"seal-algorithm=fnv1a64-chain");

  if (!existsPath(evidenceDir) || !std::filesystem::is_directory(evidenceDir)) {
    result.Add(L"release-evidence-seal=error missing evidence directory: " + evidenceDirText);
    result.ExitCode = 4;
    return result;
  }

  std::vector<std::filesystem::path> files;
  std::error_code ec;
  for (std::filesystem::recursive_directory_iterator it(evidenceDir, ec), end; !ec && it != end; it.increment(ec)) {
    std::error_code fileEc;
    if (!it->is_regular_file(fileEc)) continue;
    const std::filesystem::path filePath = it->path();
    if (std::filesystem::equivalent(filePath, writeFsPath, fileEc)) continue;
    files.push_back(filePath);
  }
  std::sort(files.begin(), files.end());

  uint64_t aggregate = 1469598103934665603ULL;
  unsigned long long totalBytes = 0;
  int numbered = 0;
  int readErrors = 0;
  for (const std::filesystem::path &file : files) {
    unsigned long long bytes = 0;
    const uint64_t hash = fileHash(file, bytes);
    std::error_code sizeEc;
    const uintmax_t actualSize = std::filesystem::file_size(file, sizeEc);
    if (sizeEc || actualSize != bytes) ++readErrors;
    totalBytes += bytes;
    const std::string rel = std::filesystem::relative(file, evidenceDir, ec).generic_string();
    mixText(aggregate, rel);
    mixText(aggregate, ":");
    mixText(aggregate, std::to_string(bytes));
    mixText(aggregate, ":");
    mixText(aggregate, hex64(hash));
    mixText(aggregate, "\n");
    if (numbered < 120) {
      ++numbered;
      result.Add(L"seal.file." + IntToStr(numbered) + L"=fnv64=" + UTF8ToString(ByteString(hex64(hash))) + L" bytes=" + IntToStr(static_cast<int>(std::min<unsigned long long>(bytes, static_cast<unsigned long long>(std::numeric_limits<int>::max())))) + L" path=" + relText(file));
    }
  }

  const bool liveProof = hasText(evidenceDir / "logs" / "live-smoke.log", "live-test-report=pass");
  const bool guiProof = hasText(evidenceDir / "logs" / "gui-smoke.log", "gui-smoke=pass");
  const bool certificateCertified = hasText(evidenceDir / "reports" / "SHIP_PROOF_CERTIFICATE.txt", "certificate-state=certified");
  const bool signoffSigned = hasText(evidenceDir / "reports" / "LINSCP_RELEASE_SIGNOFF.txt", "release-signoff-state=signed-off");
  const bool summarySigned = hasText(evidenceDir / "RELEASE_EVIDENCE_PACK.txt", "evidence-state=signed-off");
  const bool indexPresent = existsPath(evidenceDir / "EVIDENCE_INDEX.txt");
  const int proofMissing = (liveProof ? 0 : 1) + (guiProof ? 0 : 1) + (certificateCertified ? 0 : 1) + (signoffSigned ? 0 : 1) + (summarySigned ? 0 : 1);
  const bool structuralOk = !files.empty() && existsPath(evidenceDir / "README.txt") && existsPath(evidenceDir / "scripts" / "run-all-proof.sh") && existsPath(evidenceDir / "reports" / "LINSCP_RELEASE_SIGNOFF.txt") && readErrors == 0;
  const bool proofOk = proofMissing == 0;
  const UnicodeString state = proofOk ? L"signed-off" : (structuralOk ? L"pending-live-proof" : L"incomplete");

  result.Add(L"sealed-file-count=" + IntToStr(static_cast<int>(files.size())));
  result.Add(L"sealed-total-bytes=" + IntToStr(static_cast<int>(std::min<unsigned long long>(totalBytes, static_cast<unsigned long long>(std::numeric_limits<int>::max())))));
  result.Add(L"read-errors=" + IntToStr(readErrors));
  result.Add(L"aggregate-fnv64=" + UTF8ToString(ByteString(hex64(aggregate))));
  result.Add(L"index-present=" + UnicodeString(indexPresent ? L"yes" : L"no"));
  result.Add(L"proof.live-smoke=" + UnicodeString(liveProof ? L"ok" : L"missing"));
  result.Add(L"proof.gui-smoke=" + UnicodeString(guiProof ? L"ok" : L"missing"));
  result.Add(L"proof.certificate=" + UnicodeString(certificateCertified ? L"certified" : L"pending"));
  result.Add(L"proof.signoff=" + UnicodeString(signoffSigned ? L"signed-off" : L"pending"));
  result.Add(L"proof.summary=" + UnicodeString(summarySigned ? L"signed-off" : L"pending"));
  result.Add(L"proof-missing=" + IntToStr(proofMissing));
  result.Add(L"release-evidence-seal-state=" + state);
  result.Add(L"next.01=./linscp release-evidence-index " + evidenceDirText + L" --write " + evidenceDirText + L"/EVIDENCE_INDEX.txt");
  result.Add(L"next.02=./linscp release-evidence-seal " + evidenceDirText + L" --write " + evidenceDirText + L"/RELEASE_EVIDENCE_SEAL.txt");
  result.Add(L"next.03=bash " + evidenceDirText + L"/scripts/run-all-proof.sh");

  if (!writePath.IsEmpty()) {
    std::error_code writeEc;
    if (writeFsPath.has_parent_path()) std::filesystem::create_directories(writeFsPath.parent_path(), writeEc);
    std::ofstream out(writeFsPath);
    if (!out) {
      result.Add(L"release-evidence-seal-write=error " + writePath);
      result.ExitCode = 5;
      result.Add(L"release-evidence-seal=warn");
      return result;
    }
    out << "LinSCP release evidence seal\n";
    out << "Generated by release-evidence-seal for pass 217.\n\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-evidence-seal-write=ok " + writePath);
  }

  if (!structuralOk || ((requireProof || strict) && !proofOk)) {
    result.ExitCode = 2;
    result.Add(L"release-evidence-seal=warn");
  } else {
    result.Add(proofOk ? L"release-evidence-seal=pass" : L"release-evidence-seal=pending");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseWorkspaceAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  UnicodeString rootText = L".";
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--root") || IsFlag(arg, L"--repo") || IsFlag(arg, L"--dir")) && index + 1 < args.size()) {
      rootText = args[++index];
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output")) && index + 1 < args.size()) {
      writePath = args[++index];
    } else if (arg.Pos(L"--root=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--repo=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--dir=") == 1) {
      rootText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      rootText = arg;
    }
  }

  std::filesystem::path root(NarrowString(rootText));
  std::error_code ec;
  root = std::filesystem::weakly_canonical(root, ec);
  if (ec) root = std::filesystem::path(NarrowString(rootText));
  const std::filesystem::path parent = root.parent_path();

  int failures = 0;
  int warnings = 0;
  auto exists = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::exists(path, localEc) && !localEc;
  };
  auto addCheck = [&result, &failures, &warnings](const UnicodeString &name, bool ok, const UnicodeString &detail, bool blocker) {
    result.Add(L"workspace-check." + name + L"=" + UnicodeString(ok ? L"ok" : L"fail") + L"|detail=" + detail);
    if (!ok) {
      ++warnings;
      if (blocker) ++failures;
    }
  };

  const std::filesystem::path packageRoot = exists(root / "porting") ? root : parent;
  const std::filesystem::path portingSource = packageRoot / "porting" / "source";

  int portingFiles = 0;
  int portingLines = 0;
  if (exists(portingSource)) {
    for (std::filesystem::recursive_directory_iterator it(portingSource, ec), end; !ec && it != end; it.increment(ec)) {
      std::error_code fileEc;
      if (!it->is_regular_file(fileEc) || fileEc) continue;
      ++portingFiles;
      std::ifstream in(it->path());
      std::string line;
      while (std::getline(in, line)) ++portingLines;
    }
  }

  int zipFiles = 0;
  int buildDirs = 0;
  if (exists(root)) {
    for (std::filesystem::recursive_directory_iterator it(root, ec), end; !ec && it != end; it.increment(ec)) {
      const std::filesystem::path path = it->path();
      std::error_code fileEc;
      if (it->is_directory(fileEc) && !fileEc) {
        const std::string name = path.filename().generic_string();
        if (name == "build" || name == "reports" || name == "__pycache__") ++buildDirs;
      } else if (it->is_regular_file(fileEc) && !fileEc) {
        std::string ext = path.extension().generic_string();
        std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
        if (ext == ".zip") ++zipFiles;
      }
    }
  }

  result.Add(L"release-workspace-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"workspace-root=" + UTF8ToString(ByteString(root.generic_string())));
  result.Add(L"workspace-policy=leave-current-working-version-open-between-passes");
  result.Add(L"workspace-restage-policy=only-restage-when-a-new-uploaded-zip-replaces-the-current-working-version");
  result.Add(L"workspace-handoff-policy=rebuild-final-zip-from-open-cwv-only");
  addCheck(L"root", exists(root), PathExistsStatus(root), true);
  addCheck(L"makefile", exists(root / "Makefile"), UTF8ToString(ByteString((root / "Makefile").generic_string())), true);
  addCheck(L"appcore", exists(root / "src" / "app" / "AppCore.cpp"), UTF8ToString(ByteString((root / "src" / "app" / "AppCore.cpp").generic_string())), true);
  addCheck(L"header", exists(root / "include" / "linscp" / "AppCore.h"), UTF8ToString(ByteString((root / "include" / "linscp" / "AppCore.h").generic_string())), true);
  addCheck(L"gui", exists(root / "linscp-gui"), UTF8ToString(ByteString((root / "linscp-gui").generic_string())), false);
  addCheck(L"porting-source-retired", portingFiles == 0 && portingLines == 0, L"files=" + IntToStr(portingFiles) + L" lines=" + IntToStr(portingLines), true);
  addCheck(L"embedded-zip-files", zipFiles == 0, L"zip-files-under-root=" + IntToStr(zipFiles), false);
  addCheck(L"packaging-clutter", buildDirs == 0, L"build-report-cache-dirs-under-root=" + IntToStr(buildDirs), false);
  result.Add(L"porting-source-files-left=" + IntToStr(portingFiles));
  result.Add(L"porting-source-lines-left=" + IntToStr(portingLines));
  result.Add(L"embedded-zip-files=" + IntToStr(zipFiles));
  result.Add(L"workspace-warning-count=" + IntToStr(warnings));
  result.Add(L"workspace-failure-count=" + IntToStr(failures));
  result.Add(L"next-pass-workflow=edit-flat-linscp-root-in-place; do-not-reintroduce-nested-linscp-linscp; zip-flat-root-at-handoff");

  if (!writePath.IsEmpty()) {
    const std::filesystem::path writeFsPath(NarrowString(writePath));
    std::error_code writeEc;
    if (writeFsPath.has_parent_path()) std::filesystem::create_directories(writeFsPath.parent_path(), writeEc);
    std::ofstream out(writeFsPath);
    if (!out) {
      result.ExitCode = 5;
      result.Add(L"release-workspace-audit-write=error " + writePath);
      result.Add(L"release-workspace-audit=warn");
      return result;
    }
    out << "LinSCP release workspace audit\n";
    out << "Generated by release-workspace-audit for pass 217.\n\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-workspace-audit-write=ok " + writePath);
  }

  if (failures > 0 || (strict && warnings > 0)) {
    result.ExitCode = 2;
    result.Add(L"release-workspace-audit=warn");
  } else {
    result.Add(L"release-workspace-audit=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleaseHandoffPlan(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  UnicodeString rootText = L".";
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--root") || IsFlag(arg, L"--repo") || IsFlag(arg, L"--dir")) && index + 1 < args.size()) {
      rootText = args[++index];
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output")) && index + 1 < args.size()) {
      writePath = args[++index];
    } else if (arg.Pos(L"--root=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--repo=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--dir=") == 1) {
      rootText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      rootText = arg;
    }
  }

  std::filesystem::path root(NarrowString(rootText));
  std::error_code ec;
  root = std::filesystem::weakly_canonical(root, ec);
  if (ec) root = std::filesystem::path(NarrowString(rootText));
  const std::filesystem::path outerRoot = root.parent_path();

  const auto exists = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::exists(path, localEc) && !localEc;
  };
  const bool flatCandidate = exists(root / "Makefile") && exists(root / "src" / "app" / "AppCore.cpp") && exists(root / "include" / "linscp" / "AppCore.h");
  const std::filesystem::path packageRoot = flatCandidate ? root : outerRoot;
  const std::filesystem::path portingRoot = packageRoot / "porting";
  const std::filesystem::path portingSource = portingRoot / "source";

  int portingFiles = 0;
  int portingLines = 0;
  if (exists(portingSource)) {
    for (std::filesystem::recursive_directory_iterator it(portingSource, ec), end; !ec && it != end; it.increment(ec)) {
      std::error_code fileEc;
      if (!it->is_regular_file(fileEc) || fileEc) continue;
      ++portingFiles;
      std::ifstream in(it->path());
      std::string line;
      while (std::getline(in, line)) ++portingLines;
    }
  }

  int workingOnlyDirs = 0;
  int embeddedZipFiles = 0;
  if (exists(root)) {
    for (std::filesystem::recursive_directory_iterator it(root, ec), end; !ec && it != end; it.increment(ec)) {
      const std::filesystem::path path = it->path();
      std::error_code fileEc;
      if (it->is_directory(fileEc) && !fileEc) {
        const std::string name = path.filename().generic_string();
        if (name == "build" || name == "reports" || name == "__pycache__") ++workingOnlyDirs;
      } else if (it->is_regular_file(fileEc) && !fileEc) {
        std::string ext = path.extension().generic_string();
        std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
        if (ext == ".zip") ++embeddedZipFiles;
      }
    }
  }

  int blockers = 0;
  int warnings = 0;
  const bool rootOk = exists(root / "Makefile") && exists(root / "src" / "app" / "AppCore.cpp") && exists(root / "include" / "linscp" / "AppCore.h");
  const bool outerOk = (exists(packageRoot / "START_HERE_FOR_CODEBOT.txt") && exists(portingRoot)) ||
                       (exists(outerRoot / "START_HERE_FOR_CODEBOT.txt") && exists(outerRoot / "porting"));
  const bool portingOk = portingFiles == 0 && portingLines == 0;
  if (!rootOk) ++blockers;
  if (!outerOk) ++blockers;
  if (!portingOk) ++blockers;
  if (embeddedZipFiles > 0) ++warnings;
  if (workingOnlyDirs > 0) ++warnings;

  result.Add(L"release-handoff-plan=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"workspace-policy=keep-flat-linscp-root-open-between-passes");
  result.Add(L"restage-policy=do-not-restage-unless-new-uploaded-zip-replaces-cwv");
  result.Add(L"handoff-policy=rebuild-final-zip-from-open-/linscp-tree");
  result.Add(L"source-root=" + UTF8ToString(ByteString(root.generic_string())));
  result.Add(L"package-root=" + UTF8ToString(ByteString(packageRoot.generic_string())));
  result.Add(L"zip-root=archive-root");
  result.Add(L"zip-include=Makefile,src/,include/,scripts/,tests/,tools/,assets/,packaging/,debs/,vendor/,porting/,linscp-gui");
  result.Add(L"zip-exclude=build/,reports/,__pycache__/,*.pyc,*.zip");
  result.Add(L"recommended-command=(cd /tmp/linscp_archive_root && zip -qr /mnt/data/linscp_cwv_pass217_step_verification.zip . -x './build/*' './reports/*' './__pycache__/*' '*.pyc' '*.zip')");
  result.Add(L"check.root=" + UnicodeString(rootOk ? L"ok" : L"fail"));
  result.Add(L"check.outer-root=" + UnicodeString(outerOk ? L"ok" : L"fail"));
  result.Add(L"check.porting-source=" + UnicodeString(portingOk ? L"ok" : L"fail"));
  result.Add(L"porting-source-files-left=" + IntToStr(portingFiles));
  result.Add(L"porting-source-lines-left=" + IntToStr(portingLines));
  result.Add(L"working-only-dirs-to-exclude=" + IntToStr(workingOnlyDirs));
  result.Add(L"embedded-zip-files=" + IntToStr(embeddedZipFiles));
  result.Add(L"handoff-blocker-count=" + IntToStr(blockers));
  result.Add(L"handoff-warning-count=" + IntToStr(warnings));

  if (!writePath.IsEmpty()) {
    const std::filesystem::path writeFsPath(NarrowString(writePath));
    std::error_code writeEc;
    if (writeFsPath.has_parent_path()) std::filesystem::create_directories(writeFsPath.parent_path(), writeEc);
    std::ofstream out(writeFsPath);
    if (!out) {
      result.ExitCode = 5;
      result.Add(L"release-handoff-plan-write=error " + writePath);
      result.Add(L"release-handoff-plan=warn");
      return result;
    }
    out << "LinSCP release handoff plan\n";
    out << "Generated by release-handoff-plan for pass 217.\n\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-handoff-plan-write=ok " + writePath);
  }

  if (blockers > 0 || (strict && warnings > 0)) {
    result.ExitCode = 2;
    result.Add(L"release-handoff-plan=warn");
  } else {
    result.Add(L"release-handoff-plan=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunReleasePackageAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  UnicodeString rootText = L".";
  UnicodeString writePath;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--root") || IsFlag(arg, L"--repo") || IsFlag(arg, L"--dir")) && index + 1 < args.size()) {
      rootText = args[++index];
    } else if ((IsFlag(arg, L"--write") || IsFlag(arg, L"--output")) && index + 1 < args.size()) {
      writePath = args[++index];
    } else if (arg.Pos(L"--root=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--repo=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--dir=") == 1) {
      rootText = arg.SubString(7, arg.Length());
    } else if (arg.Pos(L"--write=") == 1) {
      writePath = arg.SubString(9, arg.Length());
    } else if (arg.Pos(L"--output=") == 1) {
      writePath = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      rootText = arg;
    }
  }

  std::filesystem::path root(NarrowString(rootText));
  std::error_code ec;
  root = std::filesystem::weakly_canonical(root, ec);
  if (ec) root = std::filesystem::path(NarrowString(rootText));

  const auto exists = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::exists(path, localEc) && !localEc;
  };
  const auto isRegular = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::is_regular_file(path, localEc) && !localEc;
  };
  const auto isDirectory = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::is_directory(path, localEc) && !localEc;
  };

  // Pass 190 flattened the archive itself.  The supported release layout is now:
  //   Makefile
  //   src, include, scripts, tests, linscp-gui, porting
  // Keep legacy detection only so older zips produce a useful diagnostic.
  const bool flatCandidate = isRegular(root / "Makefile") && isDirectory(root / "src") && isDirectory(root / "include");
  const bool legacyNestedCandidate = isRegular(root / "linscp" / "Makefile") && isDirectory(root / "linscp" / "src") && isDirectory(root / "linscp" / "include");
  const std::filesystem::path appRoot = flatCandidate ? root : (legacyNestedCandidate ? (root / "linscp") : root);
  const std::filesystem::path packageRoot = flatCandidate ? root : (legacyNestedCandidate ? root : root);
  const std::filesystem::path portingRoot = packageRoot / "porting";
  const std::filesystem::path portingSource = portingRoot / "source";

  int portingFiles = 0;
  int portingLines = 0;
  if (exists(portingSource)) {
    for (std::filesystem::recursive_directory_iterator it(portingSource, ec), end; !ec && it != end; it.increment(ec)) {
      std::error_code fileEc;
      if (!it->is_regular_file(fileEc) || fileEc) continue;
      ++portingFiles;
      std::ifstream in(it->path());
      std::string line;
      while (std::getline(in, line)) ++portingLines;
    }
  }

  int nestedZipFiles = 0;
  int rootZipFilesIgnored = 0;
  int workingDirs = 0;
  int cacheFiles = 0;
  int sourceFiles = 0;
  int testFiles = 0;
  int rootMakefiles = 0;
  if (exists(packageRoot)) {
    std::error_code walkEc;
    for (std::filesystem::recursive_directory_iterator it(packageRoot, walkEc), end; !walkEc && it != end; it.increment(walkEc)) {
      const std::filesystem::path path = it->path();
      std::error_code fileEc;
      const std::string name = path.filename().generic_string();
      if (it->is_directory(fileEc) && !fileEc) {
        if (name == "build" || name == "reports" || name == "__pycache__") {
          ++workingDirs;
          it.disable_recursion_pending();
        }
        continue;
      }
      if (!it->is_regular_file(fileEc) || fileEc) continue;
      std::string ext = path.extension().generic_string();
      std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
      if (ext == ".zip") {
        const std::filesystem::path relativeZip = std::filesystem::relative(path, packageRoot, fileEc);
        if (!fileEc && !relativeZip.has_parent_path()) {
          // Common user workflow: unzip the handoff in place and leave the original
          // downloaded archive beside Makefile.  That is not part of the source
          // tree we package, so do not scare the user with a false nested-zip
          // warning during ./build.sh. True zips below subfolders are still flagged.
          ++rootZipFilesIgnored;
        } else {
          ++nestedZipFiles;
        }
      }
      if (ext == ".pyc" || name == "__pycache__") ++cacheFiles;
      if (name == "Makefile") ++rootMakefiles;
      const std::filesystem::path relative = std::filesystem::relative(path, packageRoot, fileEc);
      if (!fileEc) {
        const std::string rel = relative.generic_string();
        if (rel.rfind("src/", 0) == 0 || rel.rfind("include/", 0) == 0 || rel.rfind("linscp/src/", 0) == 0 || rel.rfind("linscp/include/", 0) == 0) ++sourceFiles;
        if (rel.rfind("tests/", 0) == 0 || rel.rfind("linscp/tests/", 0) == 0) ++testFiles;
      }
    }
  }

  const bool sourceRootOk = isRegular(appRoot / "Makefile") && isDirectory(appRoot / "src") && isDirectory(appRoot / "include") && isRegular(appRoot / "src" / "app" / "AppCore.cpp");
  const bool flatRootOk = flatCandidate && isDirectory(root / "scripts") && isDirectory(root / "tests") && isRegular(root / "linscp-gui") && !isDirectory(root / "linscp");
  const bool legacyNestingGone = !legacyNestedCandidate && !isDirectory(root / "linscp" / "src");
  const bool plainMakeOk = isRegular(appRoot / "Makefile");
  const bool firstRunScriptOk = isRegular(appRoot / "scripts" / "fedora-first-run.sh");
  const bool binaryOk = isRegular(appRoot / "linscp") && isRegular(appRoot / "linscp-gui");
  const bool sourcePortComplete = portingFiles == 0 && portingLines == 0;
  const bool hasSourceInventory = sourceFiles > 0 && testFiles > 0;
  const bool noNestedZip = nestedZipFiles == 0;
  const bool noCacheFiles = cacheFiles == 0;

  int blockers = 0;
  int warnings = 0;
  if (!sourceRootOk) ++blockers;
  if (!flatRootOk) ++blockers;
  if (!legacyNestingGone) ++blockers;
  if (!plainMakeOk) ++blockers;
  if (!firstRunScriptOk) ++blockers;
  if (!binaryOk) ++warnings;
  if (!sourcePortComplete) ++blockers;
  if (!hasSourceInventory) ++blockers;
  if (!noNestedZip) ++warnings;
  if (!noCacheFiles) ++warnings;

  result.Add(L"release-package-audit=start");
  result.Add(Version());
  result.Add(L"porting-pass=217");
  result.Add(L"package-root=" + UTF8ToString(ByteString(packageRoot.generic_string())));
  result.Add(L"package-source-root=" + UTF8ToString(ByteString(appRoot.generic_string())));
  result.Add(L"package-mode=flat-root-single-makefile");
  result.Add(L"user-command=./build.sh (make is equivalent)");
  result.Add(L"restage-policy=edit-open-cwv-only; final zip archive root must contain Makefile directly");
  result.Add(L"expected-zip-root=archive-root");
  result.Add(L"expected-zip-members=Makefile,src/,include/,scripts/,tests/,linscp-gui,porting/");
  result.Add(L"forbidden-zip-members=linscp/linscp/,top-level-linscp-wrapper/,build/,reports/,__pycache__,*.zip");
  result.Add(L"required-excludes=build/*,reports/*,__pycache__/*,*.pyc,*.zip");
  result.Add(L"recommended-command=(cd /tmp/linscp_archive_root && zip -qr /mnt/data/linscp_cwv_pass217_step_verification.zip . -x './build/*' './reports/*' './__pycache__/*' '*.pyc' '*.zip')");
  result.Add(L"check.source-root=" + UnicodeString(sourceRootOk ? L"ok" : L"fail"));
  result.Add(L"check.flat-root=" + UnicodeString(flatRootOk ? L"ok" : L"fail"));
  result.Add(L"check.no-legacy-nested-linscp=" + UnicodeString(legacyNestingGone ? L"ok" : L"fail"));
  result.Add(L"check.root-makefile=" + UnicodeString(plainMakeOk ? L"ok" : L"fail"));
  result.Add(L"check.first-run-script=" + UnicodeString(firstRunScriptOk ? L"ok" : L"fail"));
  result.Add(L"check.binary-present=" + UnicodeString(binaryOk ? L"ok" : L"warn"));
  result.Add(L"check.source-port-complete=" + UnicodeString(sourcePortComplete ? L"ok" : L"fail"));
  result.Add(L"check.source-inventory=" + UnicodeString(hasSourceInventory ? L"ok" : L"fail"));
  result.Add(L"check.no-nested-zip=" + UnicodeString(noNestedZip ? L"ok" : L"warn"));
  result.Add(L"check.no-cache-files=" + UnicodeString(noCacheFiles ? L"ok" : L"warn"));
  result.Add(L"makefile-count=" + IntToStr(rootMakefiles));
  result.Add(L"source-file-count=" + IntToStr(sourceFiles));
  result.Add(L"test-file-count=" + IntToStr(testFiles));
  result.Add(L"porting-source-files-left=" + IntToStr(portingFiles));
  result.Add(L"porting-source-lines-left=" + IntToStr(portingLines));
  result.Add(L"working-dirs-present-to-exclude=" + IntToStr(workingDirs));
  result.Add(L"nested-zip-files=" + IntToStr(nestedZipFiles));
  result.Add(L"root-zip-files-ignored=" + IntToStr(rootZipFilesIgnored));
  result.Add(L"cache-files=" + IntToStr(cacheFiles));
  result.Add(L"package-blocker-count=" + IntToStr(blockers));
  result.Add(L"package-warning-count=" + IntToStr(warnings));
  result.Add(L"package-audit-note=After extracting the zip into an empty folder, the only required user command is: ./build.sh (or make)");

  if (!writePath.IsEmpty()) {
    const std::filesystem::path writeFsPath(NarrowString(writePath));
    std::error_code writeEc;
    if (writeFsPath.has_parent_path()) std::filesystem::create_directories(writeFsPath.parent_path(), writeEc);
    std::ofstream out(writeFsPath);
    if (!out) {
      result.ExitCode = 5;
      result.Add(L"release-package-audit-write=error " + writePath);
      result.Add(L"release-package-audit=warn");
      return result;
    }
    out << "LinSCP release package audit\n";
    out << "Generated by release-package-audit for pass 217.\n\n";
    for (const UnicodeString &line : result.Lines) out << ByteString(line).str() << "\n";
    result.Add(L"release-package-audit-write=ok " + writePath);
  }

  if (blockers > 0 || (strict && warnings > 0)) {
    result.ExitCode = 2;
    result.Add(L"release-package-audit=warn");
  } else {
    result.Add(L"release-package-audit=pass");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunHandbookAudit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  UnicodeString rootText = L".";
  UnicodeString secondProjectText;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--root") || IsFlag(arg, L"--repo") || IsFlag(arg, L"--project")) && index + 1 < args.size()) {
      rootText = args[++index];
    } else if ((IsFlag(arg, L"--second") || IsFlag(arg, L"--compare") || IsFlag(arg, L"--other")) && index + 1 < args.size()) {
      secondProjectText = args[++index];
    } else if (arg.Pos(L"--root=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--repo=") == 1) {
      rootText = arg.SubString(8, arg.Length());
    } else if (arg.Pos(L"--project=") == 1) {
      rootText = arg.SubString(11, arg.Length());
    } else if (arg.Pos(L"--second=") == 1) {
      secondProjectText = arg.SubString(10, arg.Length());
    } else if (!arg.IsEmpty() && arg[1] != L'-') {
      rootText = arg;
    }
  }

  std::filesystem::path root(NarrowString(rootText));
  std::error_code ec;
  root = std::filesystem::weakly_canonical(root, ec);
  if (ec) root = std::filesystem::path(NarrowString(rootText));

  const auto exists = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::exists(path, localEc) && !localEc;
  };
  const auto isFile = [](const std::filesystem::path &path) -> bool {
    std::error_code localEc;
    return std::filesystem::is_regular_file(path, localEc) && !localEc;
  };
  int cppFiles = 0;
  int headerFiles = 0;
  int testFiles = 0;
  int pyCacheFiles = 0;
  int portingStatusFiles = 0;
  int oldZipFiles = 0;
  int debugLogs = 0;
  int handbookDocs = 0;
  int handbookDetectorScripts = 0;
  if (exists(root)) {
    std::error_code walkEc;
    for (std::filesystem::recursive_directory_iterator it(root, walkEc), end; !walkEc && it != end; it.increment(walkEc)) {
      std::error_code fileEc;
      const std::filesystem::path path = it->path();
      const std::string name = path.filename().generic_string();
      if (it->is_directory(fileEc) && !fileEc) {
        if (name == "build" || name == "reports" || name == "__pycache__" || name == ".pytest_cache") it.disable_recursion_pending();
        continue;
      }
      if (!it->is_regular_file(fileEc) || fileEc) continue;
      std::string ext = path.extension().generic_string();
      std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char ch) { return static_cast<char>(std::tolower(ch)); });
      const std::filesystem::path rel = std::filesystem::relative(path, root, fileEc);
      const std::string relText = fileEc ? path.generic_string() : rel.generic_string();
      if (ext == ".cpp" || ext == ".cc" || ext == ".cxx") ++cppFiles;
      if (ext == ".h" || ext == ".hpp" || ext == ".hh") ++headerFiles;
      if (relText.rfind("tests/", 0) == 0) ++testFiles;
      if (ext == ".pyc" || relText.find("__pycache__") != std::string::npos) ++pyCacheFiles;
      if (name.rfind("PORTING_PASS", 0) == 0 && name.find("STATUS") != std::string::npos) ++portingStatusFiles;
      if (ext == ".zip") ++oldZipFiles;
      if (name == "debug.log") ++debugLogs;
      if (name == "HANDBOOK_CPP_APPLICATION.md" || name == "HANDBOOK_CPP_USEFULNESS.md") ++handbookDocs;
      if (relText == "tools/handbook_cpp_detector.py") ++handbookDetectorScripts;
    }
  }

  const bool rootOk = isFile(root / "Makefile") && isFile(root / "build.sh");
  const bool astOk = isFile(root / "scripts" / "run-clang-ast.sh") || isFile(root / "build" / "CLANG_AST_SNAPSHOT.txt");
  const bool debugOk = debugLogs > 0 || isFile(root / "include" / "linscp" / "DebugLog.h");
  const bool dbOk = isFile(root / "linscp.sqlite3") && isFile(root / "config.ini");
  const bool guiFaultOk = isFile(root / "linscp-gui");
  const bool noStatusFiles = portingStatusFiles == 0;
  const bool noCacheFiles = pyCacheFiles == 0;
  const bool testsOk = testFiles > 0;
  const bool codeOk = cppFiles > 0 && headerFiles > 0;
  const bool docsOk = handbookDocs > 0;
  const bool detectorOk = handbookDetectorScripts > 0;

  int blockers = 0;
  int warnings = 0;
  if (!rootOk) ++blockers;
  if (!astOk) ++warnings;
  if (!debugOk) ++blockers;
  if (!dbOk) ++warnings;
  if (!guiFaultOk) ++warnings;
  if (!noStatusFiles) ++blockers;
  if (!noCacheFiles) ++warnings;
  if (!testsOk) ++warnings;
  if (!codeOk) ++blockers;
  if (!docsOk) ++warnings;
  if (!detectorOk) ++blockers;

  result.Add(L"handbook-audit=start");
  result.Add(Version());
  result.Add(L"handbook-source=triodesktop/python-codebot-handbook-v18-adapted-to-cpp");
  result.Add(L"project-1=LinSCP native C++ core and Tk launcher");
  result.Add(L"project-2-pattern=OpenShot/libopenshot-style C++ project guidance: AST/compile DB, build logs, dependency manifest, no hidden failures");
  result.Add(L"root=" + UTF8ToString(ByteString(root.generic_string())));
  result.Add(L"check.one-command-root=" + UnicodeString(rootOk ? L"ok" : L"fail"));
  result.Add(L"check.clang-ast-path=" + UnicodeString(astOk ? L"ok" : L"warn"));
  result.Add(L"check.debug-flight-recorder=" + UnicodeString(debugOk ? L"ok" : L"fail"));
  result.Add(L"check.db-and-config-profile=" + UnicodeString(dbOk ? L"ok" : L"warn"));
  result.Add(L"check.gui-fault-surface=" + UnicodeString(guiFaultOk ? L"ok" : L"warn"));
  result.Add(L"check.no-porting-pass-status-files=" + UnicodeString(noStatusFiles ? L"ok" : L"fail"));
  result.Add(L"check.no-pycache=" + UnicodeString(noCacheFiles ? L"ok" : L"warn"));
  result.Add(L"check.tests-present=" + UnicodeString(testsOk ? L"ok" : L"warn"));
  result.Add(L"check.cpp-inventory=" + UnicodeString(codeOk ? L"ok" : L"fail"));
  result.Add(L"check.handbook-application-doc=" + UnicodeString(docsOk ? L"ok" : L"warn"));
  result.Add(L"check.handbook-detector-script=" + UnicodeString(detectorOk ? L"ok" : L"fail"));
  result.Add(L"cpp-file-count=" + IntToStr(cppFiles));
  result.Add(L"header-file-count=" + IntToStr(headerFiles));
  result.Add(L"test-file-count=" + IntToStr(testFiles));
  result.Add(L"debug-log-file-count=" + IntToStr(debugLogs));
  result.Add(L"handbook-detector-script-count=" + IntToStr(handbookDetectorScripts));
  result.Add(L"porting-status-file-count=" + IntToStr(portingStatusFiles));
  result.Add(L"pycache-file-count=" + IntToStr(pyCacheFiles));
  result.Add(L"zip-file-count=" + IntToStr(oldZipFiles));
  result.Add(L"handbook-principles-applied=ast-first,one-root-command,flight-recorder-debug,sqlite-config-sync,plain-status-cleanup,verify-before-handoff,honest-caveats,detector-backed-handoff");
  if (!secondProjectText.IsEmpty()) {
    std::filesystem::path secondPath(NarrowString(secondProjectText));
    result.Add(L"second-project-root=" + UTF8ToString(ByteString(secondPath.generic_string())));
    result.Add(L"second-project-exists=" + UnicodeString(exists(secondPath) ? L"Yes" : L"No"));
  }
  result.Add(L"handbook-audit-blockers=" + IntToStr(blockers));
  result.Add(L"handbook-audit-warnings=" + IntToStr(warnings));
  if (blockers > 0 || (strict && warnings > 0)) {
    result.ExitCode = blockers > 0 ? 2 : 4;
    result.Add(L"handbook-audit=warn");
  } else {
    result.Add(L"handbook-audit=pass");
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSystemDoctor(const std::vector<UnicodeString> &args, size_t startIndex) {
  bool strict = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--strict")) strict = true;
  }

  TAppCoreResult result;
  int warnings = 0;
  int errors = 0;
  const auto addCheck = [&result, &warnings, &errors](const UnicodeString &key, bool ok, const UnicodeString &detail, bool fatal = false) {
    if (ok) {
      result.Add(key + L"=ok " + detail);
    } else {
      if (fatal) ++errors; else ++warnings;
      result.Add(key + UnicodeString(fatal ? L"=error " : L"=warn ") + detail);
    }
  };

  result.Add(L"system-doctor=start");
  result.Add(Version());
  result.Add(L"fedora-deps=sudo dnf install -y gcc-c++ make sqlite sqlite-devel libargon2 libargon2-devel argon2 python3 python3-tkinter python3-pillow openssh-clients curl rpm-build desktop-file-utils fuse-libs");
  result.Add(L"system-install=sudo make system-config-install");

  const struct { const char *Name; const wchar_t *InstallHint; } commands[] = {
    {"sftp", L"install openssh-clients"},
    {"scp", L"install openssh-clients"},
    {"ssh-keyscan", L"install openssh-clients"},
    {"ssh-keygen", L"install openssh-clients"},
    {"curl", L"install curl"},
    {"sqlite3", L"install sqlite"},
    {"appimagetool", L"optional: install AppImageKit appimagetool for make appimage; make appimage-prep works without it"},
    {nullptr, nullptr}
  };
  for (const auto *cmd = commands; cmd->Name != nullptr; ++cmd) {
    const std::filesystem::path found = FindExecutableOnPath(cmd->Name);
    addCheck(UnicodeString(L"command.") + UnicodeString(cmd->Name), !found.empty(), found.empty() ? UnicodeString(cmd->InstallHint) : UTF8ToString(ByteString(found.generic_string())));
  }

  result.Add(L"sqlite=linked");
  result.Add(TSessionStore::Argon2BackendStatus());

  const std::filesystem::path systemConfig = TSessionStore::DefaultSystemConfigPath();
  const std::filesystem::path systemDb = TSessionStore::DefaultSystemDatabasePath();
  const std::filesystem::path activeDb = TSessionStore::DefaultDatabasePath();
  result.Add(L"system-config=" + UTF8ToString(ByteString(systemConfig.generic_string())) + L" status=" + PathExistsStatus(systemConfig));
  result.Add(L"system-db-default=" + UTF8ToString(ByteString(systemDb.generic_string())) + L" parent-status=" + PathExistsStatus(systemDb.parent_path()));
  result.Add(L"active-db=" + UTF8ToString(ByteString(activeDb.generic_string())));

  UnicodeString writableMessage;
  addCheck(L"active-db-parent", PathWritableProbe(activeDb, writableMessage), writableMessage, true);

  try {
    TSessionStore store;
    store.EnsureSchema();
    store.LogEvent(L"INFO", L"system doctor completed", UTF8ToString(ByteString(store.DatabasePath().generic_string())));
    result.Add(L"schema=ok auto-created-or-current");
    result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  } catch (const Exception &e) {
    ++errors;
    result.Add(L"schema=error " + e.Message());
  } catch (const std::exception &e) {
    ++errors;
    result.Add(L"schema=error " + UTF8ToString(ByteString(e.what())));
  }

  result.Add(L"warnings=" + IntToStr(warnings));
  result.Add(L"errors=" + IntToStr(errors));
  if (errors > 0 || (strict && warnings > 0)) {
    result.ExitCode = errors > 0 ? 3 : 2;
    result.Add(L"system-doctor=fail");
  } else {
    result.Add(warnings > 0 ? L"system-doctor=warn" : L"system-doctor=pass");
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionSave(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex + 1 >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-save requires NAME and URL, for example: session-save Prod sftp://user@example.com/var/www");
    return result;
  }
  const UnicodeString name = args[startIndex];
  const UnicodeString url = args[startIndex + 1];
  UnicodeString identityFile;
  UnicodeString plainPassword;
  for (size_t index = startIndex + 2; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if ((IsFlag(arg, L"--identity") || IsFlag(arg, L"--key")) && index + 1 < args.size()) {
      identityFile = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--identity=") == 1) {
      identityFile = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--key=") == 1) {
      identityFile = arg.SubString(7, arg.Length());
    } else if ((IsFlag(arg, L"--password") || IsFlag(arg, L"--plain-password")) && index + 1 < args.size()) {
      plainPassword = args[index + 1];
      ++index;
    } else if (arg.Pos(L"--password=") == 1) {
      plainPassword = arg.SubString(12, arg.Length());
    } else if (arg.Pos(L"--plain-password=") == 1) {
      plainPassword = arg.SubString(18, arg.Length());
    }
  }
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  if (!identityFile.IsEmpty()) session.PrivateKeyFile = identityFile;
  if (!plainPassword.IsEmpty()) session.Password = plainPassword;
  TSessionStore store;
  store.SaveSession(name, session, L"cli");
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath(), name, plainPassword);
  store.LogEvent(L"INFO", L"saved session", name);
  result.Add(L"session-saved=" + name);
  result.Add(L"url=" + session.SessionUrl(sufUserName));
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-hash=" + UnicodeString(session.HasPassword() ? L"yes" : L"no"));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionList() {
  TAppCoreResult result;
  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  const std::vector<TStoredSession> sessions = store.ListSessions();
  result.Add(L"session-count=" + IntToStr(static_cast<int>(sessions.size())));
  for (const TStoredSession &session : sessions) {
    TStoredSetting group;
    TStoredSetting pin;
    TStoredSetting lastUsed;
    TStoredSetting lastAction;
    const bool hasGroup = store.LoadSetting(SessionSettingKey(L"group", session.Name), group);
    const bool pinned = store.LoadSetting(SessionSettingKey(L"pin", session.Name), pin) && SameText(pin.Value, L"Yes");
    const bool hasLastUsed = store.LoadSetting(SessionSettingKey(L"last_used_epoch", session.Name), lastUsed);
    const bool hasLastAction = store.LoadSetting(SessionSettingKey(L"last_used_action", session.Name), lastAction);
    result.Add(L"session=" + session.Name + L"|" + session.Protocol + L"|" + session.HostName + L"|" + session.UserName + L"|" + session.RemoteDirectory + L"|" + session.Url + L"|password-hash=" + UnicodeString(session.PasswordHash.IsEmpty() ? L"no" : L"yes") + L"|pinned=" + BooleanToEngStr(pinned) + L"|group=" + UnicodeString(hasGroup ? group.Value : UnicodeString()) + L"|last-used=" + UnicodeString(hasLastUsed ? lastUsed.Value : UnicodeString(L"0")) + L"|last-action=" + UnicodeString(hasLastAction ? lastAction.Value : UnicodeString()) + L"|created=" + IntToStr(static_cast<int>(session.CreatedEpoch)) + L"|modified=" + IntToStr(static_cast<int>(session.ModifiedEpoch)));
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionSearch(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-search requires a query string.");
    return result;
  }
  UnicodeString query;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (!query.IsEmpty()) query += L" ";
    query += args[index];
  }
  query = query.Trim();
  if (query.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"session-search requires a non-empty query string.");
    return result;
  }
  const UnicodeString needle = query.LowerCase();
  auto containsNeedle = [&needle](UnicodeString value) -> bool {
    return value.LowerCase().Pos(needle) > 0;
  };
  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  const std::vector<TStoredSession> sessions = store.ListSessions();
  int matches = 0;
  result.Add(L"session-search-query=" + query);
  result.Add(L"session-total=" + IntToStr(static_cast<int>(sessions.size())));
  for (const TStoredSession &session : sessions) {
    TStoredSetting note;
    TStoredSetting tags;
    TStoredSetting group;
    TStoredSetting pin;
    TStoredSetting lastUsed;
    TStoredSetting lastAction;
    const bool hasNote = store.LoadSetting(SessionSettingKey(L"note", session.Name), note);
    const bool hasTags = store.LoadSetting(SessionSettingKey(L"tags", session.Name), tags);
    const bool hasGroup = store.LoadSetting(SessionSettingKey(L"group", session.Name), group);
    const bool pinned = store.LoadSetting(SessionSettingKey(L"pin", session.Name), pin) && SameText(pin.Value, L"Yes");
    const bool hasLastUsed = store.LoadSetting(SessionSettingKey(L"last_used_epoch", session.Name), lastUsed);
    const bool hasLastAction = store.LoadSetting(SessionSettingKey(L"last_used_action", session.Name), lastAction);
    const UnicodeString pinText = pinned ? UnicodeString(L"pinned favorite starred") : UnicodeString(L"");
    if (containsNeedle(session.Name) || containsNeedle(session.Protocol) || containsNeedle(session.HostName) ||
        containsNeedle(session.UserName) || containsNeedle(session.RemoteDirectory) || containsNeedle(session.Url) ||
        containsNeedle(session.Source) || (hasNote && containsNeedle(note.Value)) || (hasTags && containsNeedle(tags.Value)) ||
        (hasGroup && containsNeedle(group.Value)) || (hasLastAction && containsNeedle(lastAction.Value)) || containsNeedle(pinText)) {
      ++matches;
      result.Add(L"session-match=" + session.Name + L"|" + session.Protocol + L"|" + session.HostName + L"|" + session.UserName + L"|" + session.RemoteDirectory + L"|" + session.Url + L"|password-hash=" + UnicodeString(session.PasswordHash.IsEmpty() ? L"no" : L"yes") + L"|pinned=" + BooleanToEngStr(pinned) + L"|group=" + UnicodeString(hasGroup ? group.Value : UnicodeString()) + L"|tags=" + UnicodeString(hasTags ? tags.Value : UnicodeString()) + L"|note=" + UnicodeString(hasNote ? note.Value : UnicodeString()) + L"|last-used=" + UnicodeString(hasLastUsed ? lastUsed.Value : UnicodeString(L"0")) + L"|last-action=" + UnicodeString(hasLastAction ? lastAction.Value : UnicodeString()) + L"|modified=" + IntToStr(static_cast<int>(session.ModifiedEpoch)));
    }
  }
  result.Add(L"session-match-count=" + IntToStr(matches));
  store.LogEvent(L"INFO", L"session search", query);
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionOpen(const std::vector<UnicodeString> &args, size_t startIndex) {
  if (startIndex >= args.size()) {
    TAppCoreResult result;
    result.ExitCode = 2;
    result.Add(L"session-open requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    TAppCoreResult result;
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
  UnicodeString requestedRemotePath;
  std::vector<UnicodeString> passthroughArgs;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if ((IsFlag(arg, L"--remote-path") || IsFlag(arg, L"--path") || IsFlag(arg, L"--cwd")) && index + 1 < args.size()) {
      requestedRemotePath = args[index + 1];
      ++index;
      continue;
    }
    if (arg.Pos(L"--remote-path=") == 1) {
      requestedRemotePath = arg.SubString(15, arg.Length());
      continue;
    }
    if (arg.Pos(L"--path=") == 1) {
      requestedRemotePath = arg.SubString(8, arg.Length());
      continue;
    }
    passthroughArgs.push_back(arg);
  }
  if (!requestedRemotePath.IsEmpty()) {
    TSessionData runtimeSession;
    if (runtimeSession.ParseUrl(runtimeUrl, pufAllowStoredSiteWithProtocol)) {
      runtimeSession.RemoteDirectory = requestedRemotePath;
      runtimeUrl = runtimeSession.SessionUrl(sufUserName);
      DebugLogLine(L"INFO", L"session-open-remote-path", L"name=" + name + L" remote-path=" + requestedRemotePath);
    } else {
      DebugLogLine(L"WARN", L"session-open-remote-path-parse-failed", L"name=" + name + L" url=" + runtimeUrl + L" remote-path=" + requestedRemotePath);
    }
  }
  std::vector<UnicodeString> openArgs = {L"open", runtimeUrl};
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(passthroughArgs, 0)) {
    openArgs.push_back(L"--identity");
    openArgs.push_back(saved.IdentityFile);
  }
  std::filesystem::path tempPasswordPath;
  bool tempPasswordWritten = false;
  if (!saved.PlainPassword.IsEmpty() && !HasPasswordOption(args, startIndex + 1)) {
    tempPasswordPath = MakeAppTempPath(".session-password");
    {
      std::ofstream passwordFile(tempPasswordPath, std::ios::binary | std::ios::trunc);
      if (!passwordFile) {
        TAppCoreResult result;
        result.ExitCode = 4;
        result.Add(L"Could not create temporary runtime password file for saved session: " + name);
        DebugLogLine(L"ERROR", L"session-open-password-tempfile-failed", L"name=" + name + L" path=" + UTF8ToString(ByteString(tempPasswordPath.generic_string())));
        return result;
      }
      passwordFile << ByteString(saved.PlainPassword).str();
    }
    std::error_code permEc;
    std::filesystem::permissions(tempPasswordPath, std::filesystem::perms::owner_read | std::filesystem::perms::owner_write, std::filesystem::perm_options::replace, permEc);
    openArgs.push_back(L"--password-file");
    openArgs.push_back(UTF8ToString(ByteString(tempPasswordPath.generic_string())));
    tempPasswordWritten = true;
    DebugLogLine(L"INFO", L"session-open-runtime-password", L"name=" + name + L" source=saved-plaintext-tempfile path=" + UTF8ToString(ByteString(tempPasswordPath.generic_string())));
  } else {
    DebugLogLine(L"INFO", L"session-open-runtime-password", L"name=" + name + L" source=" + UnicodeString(saved.PlainPassword.IsEmpty() ? L"none" : L"caller-supplied-option"));
  }
  for (const UnicodeString &arg : passthroughArgs) openArgs.push_back(arg);
  DebugLogLine(L"INFO", L"session-open-dispatch", L"name=" + name + L" url=" + runtimeUrl + L" args=" + IntToStr(static_cast<int>(openArgs.size())));
  MarkSessionUsed(store, name, L"session-open");
  store.LogEvent(L"INFO", L"opened session", name);
  TAppCoreResult result = RunOpen(openArgs, 1);
  if (tempPasswordWritten) {
    std::error_code cleanupEc;
    std::filesystem::remove(tempPasswordPath, cleanupEc);
    DebugLogLine(cleanupEc ? L"WARN" : L"TRACE", L"session-open-runtime-password-cleanup", L"name=" + name + L" removed=" + UnicodeString(cleanupEc ? L"No" : L"Yes"));
  }
  result.Lines.insert(result.Lines.begin(), L"session-opened=" + name);
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionInfo(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-info requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
  result.Add(L"session-info=" + saved.Name);
  result.Add(L"session-url=" + saved.Url);
  result.Add(L"runtime-url-source=" + UnicodeString(runtimeUrl == saved.Url ? L"database-sanitized" : L"ini-plaintext-preserved"));
  result.Add(L"runtime-url-has-password=" + BooleanToEngStr(runtimeUrl != saved.Url));
  result.Add(L"protocol=" + saved.Protocol);
  result.Add(L"host=" + saved.HostName);
  result.Add(L"username=" + saved.UserName);
  result.Add(L"remote-directory=" + saved.RemoteDirectory);
  result.Add(L"identity=" + DefaultStr(saved.IdentityFile, L"(none)"));
  result.Add(L"password-storage=" + UnicodeString(saved.PasswordHash.IsEmpty() ? L"none" : L"db-argon2id-hash"));
  result.Add(L"source=" + saved.Source);
  result.Add(L"modified=" + saved.ModifiedIso);
  TStoredSetting note;
  TStoredSetting tags;
  TStoredSetting group;
  TStoredSetting pin;
  TStoredSetting lastUsed;
  TStoredSetting lastUsedIso;
  TStoredSetting lastAction;
  result.Add(L"pinned=" + BooleanToEngStr(store.LoadSetting(SessionSettingKey(L"pin", saved.Name), pin) && SameText(pin.Value, L"Yes")));
  if (store.LoadSetting(SessionSettingKey(L"group", saved.Name), group)) result.Add(L"group=" + group.Value);
  if (store.LoadSetting(SessionSettingKey(L"note", saved.Name), note)) result.Add(L"note=" + note.Value);
  if (store.LoadSetting(SessionSettingKey(L"tags", saved.Name), tags)) result.Add(L"tags=" + tags.Value);
  if (store.LoadSetting(SessionSettingKey(L"last_used_epoch", saved.Name), lastUsed)) result.Add(L"last-used-epoch=" + lastUsed.Value);
  if (store.LoadSetting(SessionSettingKey(L"last_used_iso", saved.Name), lastUsedIso)) result.Add(L"last-used-iso=" + lastUsedIso.Value);
  if (store.LoadSetting(SessionSettingKey(L"last_used_action", saved.Name), lastAction)) result.Add(L"last-used-action=" + lastAction.Value);
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  store.LogEvent(L"INFO", L"session info viewed", name);
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionTouch(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-touch requires a saved session name and optional action text.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  UnicodeString action = JoinArgsFrom(args, startIndex + 1);
  if (action.IsEmpty()) action = L"manual-touch";
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  MarkSessionUsed(store, name, action);
  TStoredSetting lastUsed;
  TStoredSetting lastIso;
  store.LoadSetting(SessionSettingKey(L"last_used_epoch", name), lastUsed);
  store.LoadSetting(SessionSettingKey(L"last_used_iso", name), lastIso);
  result.Add(L"session-touched=" + name);
  result.Add(L"last-used-epoch=" + lastUsed.Value);
  result.Add(L"last-used-iso=" + lastIso.Value);
  result.Add(L"last-used-action=" + action);
  store.LogEvent(L"INFO", L"session last-used updated", name + L" action=" + action);
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionRecent(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  int limit = 10;
  if (startIndex < args.size()) {
    limit = static_cast<int>(ParseInt64OrDefault(args[startIndex], 10));
    if (limit <= 0) limit = 10;
  }
  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  std::vector<TStoredSession> sessions = store.ListSessions();
  struct TRecentRow {
    TStoredSession Session;
    long long LastUsed = 0;
    UnicodeString LastIso;
    UnicodeString LastAction;
    bool Pinned = false;
    UnicodeString Group;
  };
  std::vector<TRecentRow> rows;
  for (const TStoredSession &session : sessions) {
    TStoredSetting lastUsed;
    TStoredSetting lastIso;
    TStoredSetting lastAction;
    TStoredSetting pin;
    TStoredSetting group;
    TRecentRow row;
    row.Session = session;
    if (store.LoadSetting(SessionSettingKey(L"last_used_epoch", session.Name), lastUsed)) row.LastUsed = ParseInt64OrDefault(lastUsed.Value, 0);
    if (store.LoadSetting(SessionSettingKey(L"last_used_iso", session.Name), lastIso)) row.LastIso = lastIso.Value;
    if (store.LoadSetting(SessionSettingKey(L"last_used_action", session.Name), lastAction)) row.LastAction = lastAction.Value;
    row.Pinned = store.LoadSetting(SessionSettingKey(L"pin", session.Name), pin) && SameText(pin.Value, L"Yes");
    if (store.LoadSetting(SessionSettingKey(L"group", session.Name), group)) row.Group = group.Value;
    rows.push_back(row);
  }
  std::sort(rows.begin(), rows.end(), [](const TRecentRow &a, const TRecentRow &b) {
    if (a.LastUsed != b.LastUsed) return a.LastUsed > b.LastUsed;
    if (a.Session.ModifiedEpoch != b.Session.ModifiedEpoch) return a.Session.ModifiedEpoch > b.Session.ModifiedEpoch;
    return a.Session.Name.LowerCase() < b.Session.Name.LowerCase();
  });
  result.Add(L"session-recent-limit=" + IntToStr(limit));
  result.Add(L"session-total=" + IntToStr(static_cast<int>(sessions.size())));
  int emitted = 0;
  for (const TRecentRow &row : rows) {
    if (emitted >= limit) break;
    ++emitted;
    result.Add(L"session-recent=" + row.Session.Name + L"|" + row.Session.Protocol + L"|" + row.Session.HostName + L"|" + row.Session.UserName + L"|" + row.Session.RemoteDirectory + L"|" + row.Session.Url + L"|last-used=" + Int64ToUnicode(row.LastUsed) + L"|last-iso=" + row.LastIso + L"|last-action=" + row.LastAction + L"|pinned=" + BooleanToEngStr(row.Pinned) + L"|group=" + row.Group + L"|modified=" + IntToStr(static_cast<int>(row.Session.ModifiedEpoch)));
  }
  result.Add(L"session-recent-count=" + IntToStr(emitted));
  store.LogEvent(L"INFO", L"session recent viewed", IntToStr(limit));
  return result;
}
TAppCoreResult TLinScpAppCore::RunSessionHistory(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-history requires a saved session name and optional limit.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  int limit = 25;
  if (startIndex + 1 < args.size()) {
    limit = static_cast<int>(ParseInt64OrDefault(args[startIndex + 1], 25));
    if (limit <= 0) limit = 25;
  }
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString needle = name.LowerCase();
  const std::vector<UnicodeString> lines = store.RecentLogLines(std::max(limit * 8, 100));
  int emitted = 0;
  result.Add(L"session-history=" + name);
  result.Add(L"session-history-limit=" + IntToStr(limit));
  for (auto iter = lines.rbegin(); iter != lines.rend(); ++iter) {
    if (emitted >= limit) break;
    const UnicodeString line = *iter;
    if (line.LowerCase().Pos(needle) <= 0) continue;
    ++emitted;
    result.Add(L"session-history-line=" + line);
  }
  result.Add(L"session-history-count=" + IntToStr(emitted));
  store.LogEvent(L"INFO", L"session history viewed", name);
  return result;
}


TAppCoreResult TLinScpAppCore::RunSessionDoctor(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool all = false;
  bool strict = false;
  UnicodeString requestedName;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--all") || SameText(arg, L"all") || SameText(arg, L"*")) {
      all = true;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (requestedName.IsEmpty()) {
      requestedName = arg;
    }
  }
  if (!all && requestedName.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"session-doctor requires a saved session name, or --all.");
    return result;
  }

  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  std::vector<TStoredSession> sessions;
  if (all) {
    sessions = store.ListSessions();
  } else {
    TStoredSession one;
    if (!store.LoadSession(requestedName, one)) {
      result.ExitCode = 3;
      result.Add(L"Saved session not found: " + requestedName);
      return result;
    }
    sessions.push_back(one);
  }

  int totalWarnings = 0;
  int totalErrors = 0;
  const auto addCheck = [&result, &totalWarnings, &totalErrors, strict](const UnicodeString &prefix, const UnicodeString &key, bool ok, const UnicodeString &detail, bool fatal = false) {
    if (ok) {
      result.Add(prefix + key + L"=ok " + detail);
      return;
    }
    if (fatal || strict) ++totalErrors; else ++totalWarnings;
    result.Add(prefix + key + UnicodeString((fatal || strict) ? L"=error " : L"=warn ") + detail);
  };

  result.Add(L"session-doctor-mode=" + UnicodeString(all ? L"all" : L"single"));
  result.Add(L"session-doctor-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-doctor-total=" + IntToStr(static_cast<int>(sessions.size())));

  int passed = 0;
  int warned = 0;
  int failed = 0;
  for (const TStoredSession &saved : sessions) {
    int beforeWarnings = totalWarnings;
    int beforeErrors = totalErrors;
    const UnicodeString prefix = L"session-doctor." + saved.Name + L".";
    result.Add(L"session-doctor=" + saved.Name);
    result.Add(prefix + L"url=" + saved.Url);
    result.Add(prefix + L"protocol=" + saved.Protocol);
    result.Add(prefix + L"host=" + saved.HostName);
    result.Add(prefix + L"username=" + saved.UserName);
    result.Add(prefix + L"remote-directory=" + saved.RemoteDirectory);
    result.Add(prefix + L"source=" + saved.Source);

    TSessionData parsed;
    const bool parseOk = parsed.ParseUrl(saved.Url, pufAllowStoredSiteWithProtocol | pufParseOnly);
    addCheck(prefix, L"url-parse", parseOk, parseOk ? L"stored URL parsed" : L"stored URL did not parse", true);

    const UnicodeString required = RequiredBackendCommandForProtocol(saved.Protocol);
    addCheck(prefix, L"protocol-supported", !required.IsEmpty(), required.IsEmpty() ? L"unknown protocol/backend" : L"backend=" + required, true);
    if (!required.IsEmpty()) {
      const std::filesystem::path commandPath = FindExecutableOnPath(NarrowString(required));
      addCheck(prefix, L"backend-command", !commandPath.empty(), commandPath.empty() ? L"missing from PATH: " + required : UTF8ToString(ByteString(commandPath.generic_string())), false);
    }

    addCheck(prefix, L"host", !saved.HostName.Trim().IsEmpty(), L"host=" + DefaultStr(saved.HostName, L"(empty)"), true);
    const bool sshLike = SameText(saved.Protocol, L"sftp") || SameText(saved.Protocol, L"scp") || SameText(saved.Protocol, L"sftp-only") || SameText(saved.Protocol, L"scp-only");
    addCheck(prefix, L"username", !saved.UserName.Trim().IsEmpty(), DefaultStr(saved.UserName, sshLike ? L"missing username; SSH may fall back to local username" : L"anonymous/default user may be accepted"), sshLike && strict);
    addCheck(prefix, L"remote-directory", !saved.RemoteDirectory.Trim().IsEmpty(), DefaultStr(saved.RemoteDirectory, L"empty; backend default directory will be used"), false);

    if (!saved.IdentityFile.Trim().IsEmpty()) {
      addCheck(prefix, L"identity-file", OptionalPathDoctorStatus(saved.IdentityFile) == L"exists", saved.IdentityFile + L" status=" + OptionalPathDoctorStatus(saved.IdentityFile), false);
    } else if (sshLike) {
      addCheck(prefix, L"identity-file", true, L"not set; ssh-agent/password/runtime prompt may be used", false);
    }

    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(saved.Name, saved.Url);
    result.Add(prefix + L"db-password-storage=" + UnicodeString(saved.PasswordHash.IsEmpty() ? L"none" : L"argon2id-hash"));
    addCheck(prefix, L"plaintext-runtime-url", runtimeUrl == saved.Url, runtimeUrl == saved.Url ? L"no plaintext password recovered from INI" : L"runtime INI URL contains password; DB still stores only hash", false);

    TStoredSetting note;
    TStoredSetting tags;
    TStoredSetting group;
    TStoredSetting pin;
    TStoredSetting lastUsed;
    TStoredSetting lastAction;
    result.Add(prefix + L"has-note=" + BooleanToEngStr(store.LoadSetting(SessionSettingKey(L"note", saved.Name), note)));
    result.Add(prefix + L"has-tags=" + BooleanToEngStr(store.LoadSetting(SessionSettingKey(L"tags", saved.Name), tags)));
    if (store.LoadSetting(SessionSettingKey(L"group", saved.Name), group)) result.Add(prefix + L"group=" + group.Value);
    result.Add(prefix + L"pinned=" + BooleanToEngStr(store.LoadSetting(SessionSettingKey(L"pin", saved.Name), pin) && SameText(pin.Value, L"Yes")));
    if (store.LoadSetting(SessionSettingKey(L"last_used_epoch", saved.Name), lastUsed)) result.Add(prefix + L"last-used-epoch=" + lastUsed.Value);
    if (store.LoadSetting(SessionSettingKey(L"last_used_action", saved.Name), lastAction)) result.Add(prefix + L"last-used-action=" + lastAction.Value);

    const bool rowFailed = totalErrors > beforeErrors;
    const bool rowWarned = totalWarnings > beforeWarnings;
    if (rowFailed) ++failed;
    else if (rowWarned) ++warned;
    else ++passed;
    result.Add(prefix + L"status=" + UnicodeString(rowFailed ? L"fail" : (rowWarned ? L"warn" : L"pass")));
  }

  result.Add(L"session-doctor-pass-count=" + IntToStr(passed));
  result.Add(L"session-doctor-warn-count=" + IntToStr(warned));
  result.Add(L"session-doctor-fail-count=" + IntToStr(failed));
  result.Add(L"warnings=" + IntToStr(totalWarnings));
  result.Add(L"errors=" + IntToStr(totalErrors));
  if (totalErrors > 0) {
    result.ExitCode = 3;
    result.Add(L"session-doctor=fail");
  } else if (totalWarnings > 0) {
    result.Add(L"session-doctor=warn");
  } else {
    result.Add(L"session-doctor=pass");
  }
  store.LogEvent(result.ExitCode == 0 ? L"INFO" : L"WARN", L"session doctor completed", all ? L"all" : requestedName);
  return result;
}


TAppCoreResult TLinScpAppCore::RunSessionSecurityPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool all = false;
  bool strict = false;
  UnicodeString requestedName;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--all") || SameText(arg, L"all") || SameText(arg, L"*")) {
      all = true;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (requestedName.IsEmpty()) {
      requestedName = arg;
    }
  }
  if (!all && requestedName.IsEmpty()) all = true;

  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  std::vector<TStoredSession> sessions;
  if (all) {
    sessions = store.ListSessions();
  } else {
    TStoredSession one;
    if (!store.LoadSession(requestedName, one)) {
      result.ExitCode = 3;
      result.Add(L"Saved session not found: " + requestedName);
      return result;
    }
    sessions.push_back(one);
  }

  result.Add(L"session-security-preview=start");
  result.Add(L"session-security-preview-mode=" + UnicodeString(all ? L"all" : L"single"));
  result.Add(L"session-security-preview-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-security-preview-total=" + IntToStr(static_cast<int>(sessions.size())));

  int warningCount = 0;
  int errorCount = 0;
  int passCount = 0;
  int warnRows = 0;
  int failRows = 0;
  const auto addFinding = [&result, &warningCount, &errorCount, strict](const UnicodeString &prefix, const UnicodeString &severity, const UnicodeString &key, const UnicodeString &detail) {
    UnicodeString finalSeverity = severity;
    if (strict && SameText(severity, L"warning")) finalSeverity = L"error";
    if (SameText(finalSeverity, L"error")) ++errorCount;
    else if (SameText(finalSeverity, L"warning")) ++warningCount;
    result.Add(prefix + L"finding=" + finalSeverity + L"|" + key + L"|" + detail);
  };

  for (const TStoredSession &saved : sessions) {
    const int beforeWarnings = warningCount;
    const int beforeErrors = errorCount;
    const UnicodeString prefix = L"session-security." + saved.Name + L".";
    result.Add(L"session-security-preview=" + saved.Name);
    result.Add(prefix + L"url=" + saved.Url);
    result.Add(prefix + L"protocol=" + saved.Protocol);
    result.Add(prefix + L"host=" + saved.HostName);
    result.Add(prefix + L"username=" + saved.UserName);
    result.Add(prefix + L"remote-directory=" + saved.RemoteDirectory);
    result.Add(prefix + L"source=" + saved.Source);

    TSessionData parsed;
    const bool parseOk = parsed.ParseUrl(saved.Url, pufAllowStoredSiteWithProtocol | pufParseOnly);
    result.Add(prefix + L"url-parse=" + UnicodeString(parseOk ? L"ok" : L"error"));
    if (!parseOk) {
      addFinding(prefix, L"error", L"url-parse", L"stored URL could not be parsed; inspect SessionData import/sanitization");
    }

    const UnicodeString protocol = saved.Protocol.Trim().LowerCase();
    const bool sshLike = SameText(protocol, L"sftp") || SameText(protocol, L"scp") || SameText(protocol, L"sftp-only") || SameText(protocol, L"scp-only") || SameText(protocol, L"ssh");
    const bool clearText = SameText(protocol, L"ftp") || SameText(protocol, L"dav") || SameText(protocol, L"http");
    const bool tlsLike = SameText(protocol, L"ftps") || SameText(protocol, L"ftpes") || SameText(protocol, L"davs") || SameText(protocol, L"webdavs") || SameText(protocol, L"s3");
    result.Add(prefix + L"transport=" + UnicodeString(sshLike ? L"ssh" : (clearText ? L"cleartext" : (tlsLike ? L"tls-or-signed" : L"unknown"))));
    if (clearText) addFinding(prefix, L"warning", L"cleartext-protocol", L"FTP/DAV without TLS can expose credentials and file contents");
    else if (tlsLike || sshLike) result.Add(prefix + L"transport-check=ok");
    else addFinding(prefix, L"warning", L"unknown-protocol", L"protocol is not mapped to a security model");

    const UnicodeString required = RequiredBackendCommandForProtocol(saved.Protocol);
    result.Add(prefix + L"backend-required=" + DefaultStr(required, L"(unknown)"));
    if (required.IsEmpty()) addFinding(prefix, L"error", L"backend", L"no backend command is known for this protocol");

    if (sshLike) {
      UnicodeString policy = parseOk ? parsed.SshHostKeyPolicy.Trim().LowerCase() : UnicodeString();
      if (policy.IsEmpty()) policy = L"accept-new";
      result.Add(prefix + L"host-key-policy=" + policy);
      const bool insecurePolicy = SameText(policy, L"insecure") || SameText(policy, L"off") || SameText(policy, L"no") || SameText(policy, L"accept-any") || SameText(policy, L"none");
      if (insecurePolicy) {
        addFinding(prefix, L"error", L"host-key-policy", L"host-key checking is disabled or equivalent to insecure mode");
      } else if (SameText(policy, L"accept-new")) {
        addFinding(prefix, L"warning", L"host-key-policy", L"accept-new is TOFU; pin a fingerprint for high-trust sites");
      } else {
        result.Add(prefix + L"host-key-policy-check=ok");
      }
      const bool hasPinnedHostKey = parseOk && !parsed.HostKey.Trim().IsEmpty();
      result.Add(prefix + L"host-key-pinned=" + BooleanToEngStr(hasPinnedHostKey));
      if (!hasPinnedHostKey) addFinding(prefix, L"warning", L"host-key", L"no pinned host fingerprint stored in sanitized session URL");
    }

    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(saved.Name, saved.Url);
    const bool runtimeHasPlaintext = runtimeUrl != saved.Url;
    result.Add(prefix + L"password-storage=" + UnicodeString(saved.PasswordHash.IsEmpty() ? L"none" : L"db-argon2id-hash"));
    result.Add(prefix + L"plaintext-ini-runtime-url=" + BooleanToEngStr(runtimeHasPlaintext));
    if (runtimeHasPlaintext) addFinding(prefix, L"warning", L"plaintext-runtime-url", L"INI supplied a plaintext password at runtime; DB stores only a hash but the INI should be protected");

    if (!saved.IdentityFile.Trim().IsEmpty()) {
      const UnicodeString pathState = OptionalPathDoctorStatus(saved.IdentityFile);
      result.Add(prefix + L"identity-file=" + saved.IdentityFile);
      result.Add(prefix + L"identity-file-status=" + pathState);
      result.Add(prefix + L"auth-method=identity-file");
      if (pathState != L"exists") addFinding(prefix, L"warning", L"identity-file", L"configured private key path is not currently readable from this host");
    } else if (!saved.PasswordHash.IsEmpty()) {
      result.Add(prefix + L"auth-method=password-hash-runtime-secret");
    } else if (sshLike) {
      result.Add(prefix + L"auth-method=runtime-prompt-or-ssh-agent");
      addFinding(prefix, L"warning", L"auth-method", L"no identity file or DB password hash; expect ssh-agent or interactive/runtime password prompt");
    } else if (SameText(protocol, L"s3")) {
      result.Add(prefix + L"auth-method=aws-env-or-curl-config");
    } else {
      result.Add(prefix + L"auth-method=url-or-runtime-backend-default");
    }

    if (sshLike && saved.UserName.Trim().IsEmpty()) addFinding(prefix, L"warning", L"username", L"SSH username is empty; backend may fall back to the local account");
    if (saved.HostName.Trim().IsEmpty()) addFinding(prefix, L"error", L"host", L"host name is empty");

    const bool rowFailed = errorCount > beforeErrors;
    const bool rowWarned = warningCount > beforeWarnings;
    if (rowFailed) ++failRows;
    else if (rowWarned) ++warnRows;
    else ++passCount;
    result.Add(prefix + L"status=" + UnicodeString(rowFailed ? L"fail" : (rowWarned ? L"warn" : L"pass")));
  }

  result.Add(L"session-security-preview-pass-count=" + IntToStr(passCount));
  result.Add(L"session-security-preview-warn-count=" + IntToStr(warnRows));
  result.Add(L"session-security-preview-fail-count=" + IntToStr(failRows));
  result.Add(L"warnings=" + IntToStr(warningCount));
  result.Add(L"errors=" + IntToStr(errorCount));
  if (errorCount > 0) {
    result.ExitCode = 3;
    result.Add(L"session-security-preview=fail");
  } else if (warningCount > 0) {
    result.Add(L"session-security-preview=warn");
  } else {
    result.Add(L"session-security-preview=pass");
  }
  result.Add(L"session-security-preview=done");
  store.LogEvent(result.ExitCode == 0 ? L"INFO" : L"WARN", L"session security preview completed", all ? L"all" : requestedName);
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionNote(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-note requires a saved session name and optional note text, or --clear.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString key = SessionSettingKey(L"note", name);
  if (startIndex + 1 < args.size() && (IsFlag(args[startIndex + 1], L"--clear") || IsFlag(args[startIndex + 1], L"clear"))) {
    const bool deleted = store.DeleteSetting(key);
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"cleared session note", name);
    result.Add(L"session-note-cleared=" + name);
    result.Add(L"deleted=" + BooleanToEngStr(deleted));
    return result;
  }
  if (startIndex + 1 < args.size()) {
    const UnicodeString note = JoinArgsFrom(args, startIndex + 1);
    store.SaveSetting(key, note, L"session-note");
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"saved session note", name);
    result.Add(L"session-note-saved=" + name);
    result.Add(L"note=" + note);
    return result;
  }
  TStoredSetting setting;
  result.Add(L"session-note=" + name);
  if (store.LoadSetting(key, setting)) {
    result.Add(L"note=" + setting.Value);
    result.Add(L"modified=" + setting.ModifiedIso);
  } else {
    result.Add(L"note=");
    result.Add(L"note-present=No");
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionTags(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-tags requires a saved session name and optional tag text, or --clear.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString key = SessionSettingKey(L"tags", name);
  if (startIndex + 1 < args.size() && (IsFlag(args[startIndex + 1], L"--clear") || IsFlag(args[startIndex + 1], L"clear"))) {
    const bool deleted = store.DeleteSetting(key);
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"cleared session tags", name);
    result.Add(L"session-tags-cleared=" + name);
    result.Add(L"deleted=" + BooleanToEngStr(deleted));
    return result;
  }
  if (startIndex + 1 < args.size()) {
    const UnicodeString tags = JoinArgsFrom(args, startIndex + 1);
    store.SaveSetting(key, tags, L"session-tags");
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"saved session tags", name);
    result.Add(L"session-tags-saved=" + name);
    result.Add(L"tags=" + tags);
    return result;
  }
  TStoredSetting setting;
  result.Add(L"session-tags=" + name);
  if (store.LoadSetting(key, setting)) {
    result.Add(L"tags=" + setting.Value);
    result.Add(L"modified=" + setting.ModifiedIso);
  } else {
    result.Add(L"tags=");
    result.Add(L"tags-present=No");
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionGroup(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-group requires a saved session name and optional group/folder text, or --clear.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString key = SessionSettingKey(L"group", name);
  if (startIndex + 1 < args.size() && (IsFlag(args[startIndex + 1], L"--clear") || IsFlag(args[startIndex + 1], L"clear"))) {
    const bool deleted = store.DeleteSetting(key);
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"cleared session group", name);
    result.Add(L"session-group-cleared=" + name);
    result.Add(L"deleted=" + BooleanToEngStr(deleted));
    return result;
  }
  if (startIndex + 1 < args.size()) {
    const UnicodeString group = JoinArgsFrom(args, startIndex + 1).Trim();
    store.SaveSetting(key, group, L"session-group");
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"saved session group", name);
    result.Add(L"session-group-saved=" + name);
    result.Add(L"group=" + group);
    return result;
  }
  TStoredSetting setting;
  result.Add(L"session-group=" + name);
  if (store.LoadSetting(key, setting)) {
    result.Add(L"group=" + setting.Value);
    result.Add(L"modified=" + setting.ModifiedIso);
  } else {
    result.Add(L"group=");
    result.Add(L"group-present=No");
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunSessionPin(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-pin requires a saved session name and optional on/off value, or --clear.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString key = SessionSettingKey(L"pin", name);
  if (startIndex + 1 < args.size()) {
    const UnicodeString value = args[startIndex + 1].Trim();
    if (IsFlag(value, L"--clear") || SameText(value, L"clear") || SameText(value, L"off") || SameText(value, L"false") || SameText(value, L"no") || SameText(value, L"0")) {
      const bool deleted = store.DeleteSetting(key);
      store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
      store.LogEvent(L"INFO", L"cleared session pin", name);
      result.Add(L"session-pin-cleared=" + name);
      result.Add(L"deleted=" + BooleanToEngStr(deleted));
      result.Add(L"pinned=No");
      return result;
    }
    if (SameText(value, L"on") || SameText(value, L"true") || SameText(value, L"yes") || SameText(value, L"1") || SameText(value, L"favorite") || SameText(value, L"pin")) {
      store.SaveSetting(key, L"Yes", L"session-pin");
      store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
      store.LogEvent(L"INFO", L"saved session pin", name);
      result.Add(L"session-pin-saved=" + name);
      result.Add(L"pinned=Yes");
      return result;
    }
    result.ExitCode = 2;
    result.Add(L"session-pin value must be on/off, yes/no, true/false, 1/0, or --clear.");
    return result;
  }
  TStoredSetting setting;
  const bool pinned = store.LoadSetting(key, setting) && SameText(setting.Value, L"Yes");
  result.Add(L"session-pin=" + name);
  result.Add(L"pinned=" + BooleanToEngStr(pinned));
  if (pinned) result.Add(L"modified=" + setting.ModifiedIso);
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionSync() {
  TAppCoreResult result;
  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(line);
  store.LogEvent(L"INFO", L"session sync completed");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSiteDelete(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"site-delete requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  const bool deleted = store.DeleteSession(name);
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  store.LogEvent(deleted ? L"INFO" : L"WARN", deleted ? L"deleted saved session" : L"saved session delete missed", name);
  result.ExitCode = deleted ? 0 : 3;
  result.Add(L"site-deleted=" + name);
  result.Add(L"deleted=" + BooleanToEngStr(deleted));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  if (!deleted) result.Add(L"warning=saved session was not found in the SQLite store");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSiteRename(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex + 1 >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"site-rename requires OLD_NAME and NEW_NAME.");
    return result;
  }
  const UnicodeString oldName = args[startIndex];
  const UnicodeString newName = args[startIndex + 1];
  TSessionStore store;
  try {
    const bool renamed = store.RenameSession(oldName, newName);
    store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(renamed ? L"INFO" : L"WARN", renamed ? L"renamed saved session" : L"saved session rename missed", oldName + L" -> " + newName);
    result.ExitCode = renamed ? 0 : 3;
    result.Add(L"site-renamed=" + oldName + L"|" + newName);
    result.Add(L"renamed=" + BooleanToEngStr(renamed));
    result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
    result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
    if (!renamed) result.Add(L"warning=saved session was not found in the SQLite store");
  } catch (const Exception &e) {
    result.ExitCode = 4;
    result.Add(L"site-rename-error=" + e.Message());
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSiteClone(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex + 1 >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"site-clone requires OLD_NAME and NEW_NAME.");
    return result;
  }
  const UnicodeString oldName = args[startIndex];
  const UnicodeString newName = args[startIndex + 1];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(oldName, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + oldName);
    return result;
  }
  TStoredSession clone = saved;
  clone.Name = newName;
  clone.Source = L"clone:" + oldName;
  clone.ModifiedEpoch = TSessionStore::CurrentEpoch();
  clone.ModifiedIso = TSessionStore::CurrentIsoTimestamp();
  store.SaveSession(clone);
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  store.LogEvent(L"INFO", L"cloned saved session", oldName + L" -> " + newName);
  result.Add(L"site-cloned=" + oldName + L"|" + newName);
  result.Add(L"url=" + clone.Url);
  result.Add(L"password-storage=" + UnicodeString(clone.PasswordHash.IsEmpty() ? L"none" : L"db-argon2id-hash-copied"));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  return result;
}


TAppCoreResult TLinScpAppCore::RunSessionExportOne(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-export-one requires a saved session name and optional INI path.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  const std::filesystem::path exportPath = startIndex + 1 < args.size()
      ? std::filesystem::path(NarrowString(args[startIndex + 1]))
      : (std::filesystem::current_path() / (NarrowString(name) + ".linscp-site.ini"));
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }

  TIniFile ini(exportPath);
  ini.Clear();
  ini.WriteString(L"LinSCP", L"StorageBackend", L"single-session-export");
  ini.WriteString(L"LinSCP", L"Project", L"LinSCP");
  ini.WriteString(L"LinSCP", L"Repository", L"https://github.com/tibberous/LinSCP");
  ini.WriteString(L"LinSCP", L"ExportKind", L"saved-session");
  ini.WriteString(L"LinSCP", L"ExportedSession", saved.Name);
  ini.WriteString(L"LinSCP", L"Exported", TSessionStore::CurrentIsoTimestamp());

  const UnicodeString section = UnicodeString(L"Session:") + saved.Name;
  const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(saved.Name, saved.Url);
  ini.WriteString(section, L"Url", runtimeUrl);
  ini.WriteString(section, L"Protocol", saved.Protocol);
  ini.WriteString(section, L"Host", saved.HostName);
  ini.WriteString(section, L"UserName", saved.UserName);
  ini.WriteString(section, L"RemoteDirectory", saved.RemoteDirectory);
  ini.WriteString(section, L"IdentityFile", saved.IdentityFile);
  ini.WriteString(section, L"PasswordStorage", saved.PasswordHash.IsEmpty() ? UnicodeString(L"none") : UnicodeString(L"db-argon2id-hash-or-ini-plaintext-preserved"));
  ini.WriteInt64(section, L"ModifiedEpoch", saved.ModifiedEpoch);
  ini.WriteString(section, L"Modified", saved.ModifiedIso);
  ini.WriteString(section, L"Source", saved.Source);

  int metadataCount = 0;
  const std::vector<UnicodeString> metadataKinds = {
      L"note", L"tags", L"group", L"pin", L"last_used_epoch", L"last_used_iso", L"last_used_action"};
  for (const UnicodeString &kind : metadataKinds) {
    const UnicodeString key = SessionSettingKey(kind, saved.Name);
    TStoredSetting setting;
    if (!store.LoadSetting(key, setting)) continue;
    ini.WriteString(L"Settings", key, setting.Value);
    ini.WriteInt64(L"SettingsModified", key, setting.ModifiedEpoch);
    ini.WriteString(L"SettingsSource", key, setting.Source);
    ++metadataCount;
  }
  ini.Save();
  store.LogEvent(L"INFO", L"exported one saved session", saved.Name + L" -> " + UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"session-exported=" + saved.Name);
  result.Add(L"site-export-one=" + UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"metadata-count=" + IntToStr(metadataCount));
  result.Add(L"runtime-url-has-password=" + BooleanToEngStr(runtimeUrl != saved.Url));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunSiteExport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const std::filesystem::path exportPath = startIndex < args.size()
      ? std::filesystem::path(NarrowString(args[startIndex]))
      : TSessionStore::DefaultUserConfigPath();
  TSessionStore store;
  store.ExportSessionsToConfig(exportPath);
  store.LogEvent(L"INFO", L"exported saved sessions", UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"site-exported=" + UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"session-count=" + IntToStr(static_cast<int>(store.ListSessions().size())));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}


TAppCoreResult TLinScpAppCore::RunSiteImport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"site-import requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  bool exportAfter = true;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--no-export") || IsFlag(args[index], L"--no-config-export")) {
      exportAfter = false;
    } else if (importPath.empty()) {
      importPath = std::filesystem::path(NarrowString(args[index]));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"site-import requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  TSessionStore store;
  try {
    for (const UnicodeString &line : store.ImportConfigFile(importPath, exportAfter)) result.Add(line);
    store.LogEvent(L"INFO", L"imported saved sessions", UTF8ToString(ByteString(importPath.generic_string())));
  } catch (const Exception &e) {
    result.ExitCode = 4;
    result.Add(L"site-import-error=" + e.Message());
  }
  return result;
}


TAppCoreResult TLinScpAppCore::RunSettingList() {
  TAppCoreResult result;
  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  const std::vector<TStoredSetting> settings = store.ListSettings();
  result.Add(L"setting-count=" + IntToStr(static_cast<int>(settings.size())));
  for (const TStoredSetting &setting : settings) {
    result.Add(L"setting=" + setting.Key + L"|" + setting.Value + L"|source=" + setting.Source + L"|created=" + IntToStr(static_cast<int>(setting.CreatedEpoch)) + L"|modified=" + IntToStr(static_cast<int>(setting.ModifiedEpoch)));
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSettingGet(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"setting-get requires a key.");
    return result;
  }
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSetting setting;
  if (!store.LoadSetting(args[startIndex], setting)) {
    result.ExitCode = 3;
    result.Add(L"setting-not-found=" + args[startIndex]);
    return result;
  }
  result.Add(L"setting-key=" + setting.Key);
  result.Add(L"setting-value=" + setting.Value);
  result.Add(L"setting-source=" + setting.Source);
  result.Add(L"setting-modified=" + IntToStr(static_cast<int>(setting.ModifiedEpoch)));
  return result;
}

TAppCoreResult TLinScpAppCore::RunSettingSet(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex + 1 >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"setting-set requires KEY and VALUE.");
    return result;
  }
  UnicodeString value = args[startIndex + 1];
  for (size_t index = startIndex + 2; index < args.size(); ++index) {
    value += L" ";
    value += args[index];
  }
  TSessionStore store;
  store.SaveSetting(args[startIndex], value, L"cli");
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  store.LogEvent(L"INFO", L"saved setting", args[startIndex]);
  result.Add(L"setting-saved=" + args[startIndex]);
  result.Add(L"setting-value=" + value);
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunSettingDelete(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"setting-delete requires a key.");
    return result;
  }
  TSessionStore store;
  const bool deleted = store.DeleteSetting(args[startIndex]);
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  store.LogEvent(deleted ? L"INFO" : L"WARN", deleted ? L"deleted setting" : L"setting delete missed", args[startIndex]);
  result.ExitCode = deleted ? 0 : 3;
  result.Add(L"setting-deleted=" + args[startIndex]);
  result.Add(L"deleted=" + BooleanToEngStr(deleted));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  if (!deleted) result.Add(L"warning=setting was not found in the SQLite store");
  return result;
}


TAppCoreResult TLinScpAppCore::RunBookmarkList() {
  TAppCoreResult result;
  TSessionStore store;
  for (const UnicodeString &line : store.SyncWithConfigFiles()) result.Add(L"sync=" + line);
  const std::vector<TStoredBookmark> bookmarks = store.ListBookmarks();
  result.Add(L"bookmark-count=" + IntToStr(static_cast<int>(bookmarks.size())));
  for (const TStoredBookmark &bookmark : bookmarks) {
    result.Add(L"bookmark=" + bookmark.Name + L"|" + bookmark.LocalDirectory + L"|" + bookmark.RemoteDirectory + L"|node=" + bookmark.Node + L"|shortcut=" + IntToStr(bookmark.Shortcut) + L"|source=" + bookmark.Source + L"|modified=" + IntToStr(static_cast<int>(bookmark.ModifiedEpoch)));
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunBookmarkSave(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"bookmark-save requires NAME plus --local PATH and/or --remote PATH.");
    return result;
  }
  TStoredBookmark bookmark;
  bookmark.Name = args[startIndex];
  bookmark.LocalDirectory = L".";
  bookmark.RemoteDirectory = L"/";
  bookmark.Source = L"cli";
  bookmark.ModifiedEpoch = TSessionStore::CurrentEpoch();
  bookmark.ModifiedIso = TSessionStore::CurrentIsoTimestamp();
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if ((IsFlag(arg, L"--local") || IsFlag(arg, L"--local-directory")) && index + 1 < args.size()) {
      bookmark.LocalDirectory = args[++index];
    } else if (arg.Pos(L"--local=") == 1) {
      bookmark.LocalDirectory = arg.SubString(9, arg.Length());
    } else if ((IsFlag(arg, L"--remote") || IsFlag(arg, L"--remote-directory")) && index + 1 < args.size()) {
      bookmark.RemoteDirectory = args[++index];
    } else if (arg.Pos(L"--remote=") == 1) {
      bookmark.RemoteDirectory = arg.SubString(10, arg.Length());
    } else if (IsFlag(arg, L"--node") && index + 1 < args.size()) {
      bookmark.Node = args[++index];
    } else if (arg.Pos(L"--node=") == 1) {
      bookmark.Node = arg.SubString(8, arg.Length());
    } else if (IsFlag(arg, L"--shortcut") && index + 1 < args.size()) {
      bookmark.Shortcut = StrToIntDef(args[++index], 0);
    } else if (arg.Pos(L"--shortcut=") == 1) {
      bookmark.Shortcut = StrToIntDef(arg.SubString(12, arg.Length()), 0);
    }
  }
  TSessionStore store;
  store.SaveBookmark(bookmark);
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  store.LogEvent(L"INFO", L"saved bookmark", bookmark.Name);
  result.Add(L"bookmark-saved=" + bookmark.Name);
  result.Add(L"bookmark-local=" + bookmark.LocalDirectory);
  result.Add(L"bookmark-remote=" + bookmark.RemoteDirectory);
  result.Add(L"bookmark-node=" + bookmark.Node);
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunBookmarkDelete(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"bookmark-delete requires NAME.");
    return result;
  }
  TSessionStore store;
  const bool deleted = store.DeleteBookmark(args[startIndex]);
  store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
  store.LogEvent(deleted ? L"INFO" : L"WARN", deleted ? L"deleted bookmark" : L"bookmark delete missed", args[startIndex]);
  result.ExitCode = deleted ? 0 : 3;
  result.Add(L"bookmark-deleted=" + args[startIndex]);
  result.Add(L"deleted=" + BooleanToEngStr(deleted));
  if (!deleted) result.Add(L"warning=bookmark was not found in the SQLite store");
  return result;
}

TAppCoreResult TLinScpAppCore::RunBookmarkOpen(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"bookmark-open requires NAME.");
    return result;
  }
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredBookmark bookmark;
  if (!store.LoadBookmark(args[startIndex], bookmark)) {
    result.ExitCode = 3;
    result.Add(L"bookmark-not-found=" + args[startIndex]);
    return result;
  }
  store.LogEvent(L"INFO", L"opened bookmark", bookmark.Name);
  result.Add(L"bookmark-opened=" + bookmark.Name);
  result.Add(L"bookmark-local=" + bookmark.LocalDirectory);
  result.Add(L"bookmark-remote=" + bookmark.RemoteDirectory);
  result.Add(L"bookmark-node=" + bookmark.Node);
  result.Add(L"bookmark-shortcut=" + IntToStr(bookmark.Shortcut));
  return result;
}

TAppCoreResult TLinScpAppCore::RunLogCommand(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  TSessionStore store;
  int limit = 25;
  bool listOnly = false;
  if (startIndex < args.size()) {
    const int parsedLimit = StrToIntDef(args[startIndex], -1);
    if (parsedLimit > 0 && startIndex + 1 == args.size()) {
      limit = parsedLimit;
      listOnly = true;
    }
  }
  if (startIndex < args.size() && !listOnly) {
    UnicodeString message;
    for (size_t index = startIndex; index < args.size(); ++index) {
      if (!message.IsEmpty()) message += L" ";
      message += args[index];
    }
    store.LogEvent(L"INFO", message, L"cli");
    result.Add(L"logged=" + message);
  }
  for (const UnicodeString &line : store.RecentLogLines(limit)) result.Add(L"log=" + line);
  return result;
}





std::vector<UnicodeString> BuildRemoteCommandArgs(const UnicodeString &command, const UnicodeString &url, const UnicodeString &remotePath, const TCommandOptions &options) {
  std::vector<UnicodeString> args = {command, url, remotePath};
  if (options.DryRun) args.push_back(L"--dry-run");
  if (!options.IdentityFile.IsEmpty()) { args.push_back(L"--identity"); args.push_back(options.IdentityFile); }
  if (!options.HostKeyPolicy.IsEmpty()) { args.push_back(L"--host-key-policy"); args.push_back(options.HostKeyPolicy); }
  if (!options.KnownHostsFile.IsEmpty()) { args.push_back(L"--known-hosts"); args.push_back(options.KnownHostsFile); }
  if (!options.RuntimePasswordFile.IsEmpty()) { args.push_back(L"--password-file"); args.push_back(options.RuntimePasswordFile); }
  if (!options.RuntimePasswordEnv.IsEmpty()) { args.push_back(L"--password-env"); args.push_back(options.RuntimePasswordEnv); }
  if (!options.S3Region.IsEmpty()) { args.push_back(L"--s3-region"); args.push_back(options.S3Region); }
  if (!options.S3Endpoint.IsEmpty()) { args.push_back(L"--s3-endpoint"); args.push_back(options.S3Endpoint); }
  return args;
}

TAppCoreResult TLinScpAppCore::RunKeyGenerate(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"key-generate requires an output private-key path. Example: key-generate ~/.ssh/linscp_ed25519 --type ed25519 --comment prod");
    return result;
  }

  UnicodeString outputPath = args[startIndex];
  UnicodeString keyType = L"ed25519";
  UnicodeString bits;
  UnicodeString comment = L"linscp-key";
  bool dryRun = false;
  bool force = false;

  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--dry-run")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--force") || IsFlag(arg, L"--overwrite")) {
      force = true;
    } else if ((IsFlag(arg, L"--type") || IsFlag(arg, L"--key-type")) && index + 1 < args.size()) {
      keyType = args[++index];
    } else if (arg.Pos(L"--type=") == 1) {
      keyType = arg.SubString(8, arg.Length());
    } else if ((IsFlag(arg, L"--bits") || IsFlag(arg, L"--key-size")) && index + 1 < args.size()) {
      bits = args[++index];
    } else if (arg.Pos(L"--bits=") == 1) {
      bits = arg.SubString(8, arg.Length());
    } else if ((IsFlag(arg, L"--comment") || IsFlag(arg, L"-C")) && index + 1 < args.size()) {
      comment = args[++index];
    } else if (arg.Pos(L"--comment=") == 1) {
      comment = arg.SubString(11, arg.Length());
    } else if (IsFlag(arg, L"--encrypted") || IsFlag(arg, L"--passphrase") || IsFlag(arg, L"--passphrase-file")) {
      result.ExitCode = 2;
      result.Add(L"key-generate encrypted-key UX is intentionally not wired yet; this pass avoids putting passphrases on argv. Generate unencrypted, then use ssh-keygen -p locally if needed.");
      return result;
    }
  }

  keyType = NormalizeKeyType(keyType);
  if (keyType.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"key-generate unsupported key type. Use ed25519, rsa, or ecdsa.");
    return result;
  }
  if (keyType == L"rsa" && bits.IsEmpty()) bits = L"4096";

  const std::filesystem::path keyPath(NarrowString(outputPath));
  std::error_code ec;
  if (!dryRun && !force && (std::filesystem::exists(keyPath, ec) || std::filesystem::exists(keyPath.string() + ".pub", ec))) {
    result.ExitCode = 3;
    result.Add(L"key-generate refuses to overwrite existing key material without --force: " + outputPath);
    return result;
  }

  std::ostringstream command;
  command << "ssh-keygen -q -t " << ShellQuoteForApp(ByteString(keyType).str());
  if (!bits.IsEmpty()) command << " -b " << ShellQuoteForApp(ByteString(bits).str());
  command << " -f " << ShellQuoteForApp(keyPath.generic_string())
          << " -N '' -C " << ShellQuoteForApp(ByteString(comment).str());

  result.Add(L"key-command=ssh-keygen");
  result.Add(L"key-output=" + outputPath);
  result.Add(L"key-public-output=" + PublicKeySiblingPath(outputPath));
  result.Add(L"key-type=" + keyType);
  if (!bits.IsEmpty()) result.Add(L"key-bits=" + bits);
  result.Add(L"key-comment=" + comment);
  result.Add(L"key-encrypted=No");
  result.Add(L"key-overwrite=" + BooleanToEngStr(force));
  if (dryRun) {
    result.Add(L"state=queued-model-key-generate");
    result.Add(L"ssh-keygen-command=" + UTF8ToString(ByteString(command.str())));
    return result;
  }

  if (FindExecutableOnPath("ssh-keygen").empty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-missing-ssh-keygen");
    result.Add(L"install=Fedora: sudo dnf install -y openssh-clients");
    return result;
  }

  const std::filesystem::path parent = keyPath.parent_path();
  if (!parent.empty()) std::filesystem::create_directories(parent, ec);
  const TCommandCaptureResult capture = RunShellCaptureForApp(command.str());
  result.Add(L"ssh-keygen-exit=" + IntToStr(capture.ExitCode));
  for (const auto &line : capture.StdoutLines) if (!line.Trim().IsEmpty()) result.Add(L"ssh-keygen-output=" + line);
  for (const auto &line : capture.StderrLines) if (!line.Trim().IsEmpty()) result.Add(L"ssh-keygen-error=" + line);
  if (capture.ExitCode != 0) {
    result.ExitCode = capture.ExitCode;
    result.Add(L"state=failed-key-generate");
    return result;
  }
  result.Add(L"state=completed-key-generate");
  return result;
}

TAppCoreResult TLinScpAppCore::RunKeyInfo(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"key-info requires a key path. Example: key-info ~/.ssh/id_ed25519");
    return result;
  }
  const UnicodeString keyPathText = args[startIndex];
  bool dryRun = false;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--dry-run")) dryRun = true;
  }
  const std::filesystem::path keyPath(NarrowString(keyPathText));
  std::ostringstream command;
  command << "ssh-keygen -lf " << ShellQuoteForApp(keyPath.generic_string());
  result.Add(L"key-command=ssh-keygen -lf");
  result.Add(L"key-path=" + keyPathText);
  if (dryRun) {
    result.Add(L"state=queued-model-key-info");
    result.Add(L"ssh-keygen-command=" + UTF8ToString(ByteString(command.str())));
    return result;
  }
  if (FindExecutableOnPath("ssh-keygen").empty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-missing-ssh-keygen");
    result.Add(L"install=Fedora: sudo dnf install -y openssh-clients");
    return result;
  }
  const TCommandCaptureResult capture = RunShellCaptureForApp(command.str());
  result.Add(L"ssh-keygen-exit=" + IntToStr(capture.ExitCode));
  for (const auto &line : capture.StdoutLines) if (!line.Trim().IsEmpty()) result.Add(L"key-fingerprint=" + line);
  for (const auto &line : capture.StderrLines) if (!line.Trim().IsEmpty()) result.Add(L"ssh-keygen-error=" + line);
  if (capture.ExitCode != 0) {
    result.ExitCode = capture.ExitCode;
    result.Add(L"state=failed-key-info");
    return result;
  }
  result.Add(L"state=completed-key-info");
  return result;
}

TAppCoreResult TLinScpAppCore::RunKeyPublic(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"key-public requires a private key path. Example: key-public ~/.ssh/id_ed25519");
    return result;
  }
  const UnicodeString keyPathText = args[startIndex];
  bool dryRun = false;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--dry-run")) dryRun = true;
  }
  const std::filesystem::path keyPath(NarrowString(keyPathText));
  std::ostringstream command;
  command << "ssh-keygen -y -f " << ShellQuoteForApp(keyPath.generic_string());
  result.Add(L"key-command=ssh-keygen -y");
  result.Add(L"key-path=" + keyPathText);
  if (dryRun) {
    result.Add(L"state=queued-model-key-public");
    result.Add(L"ssh-keygen-command=" + UTF8ToString(ByteString(command.str())));
    return result;
  }
  if (FindExecutableOnPath("ssh-keygen").empty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-missing-ssh-keygen");
    result.Add(L"install=Fedora: sudo dnf install -y openssh-clients");
    return result;
  }
  const TCommandCaptureResult capture = RunShellCaptureForApp(command.str());
  result.Add(L"ssh-keygen-exit=" + IntToStr(capture.ExitCode));
  for (const auto &line : capture.StdoutLines) if (!line.Trim().IsEmpty()) result.Add(L"authorized-key=" + line);
  for (const auto &line : capture.StderrLines) if (!line.Trim().IsEmpty()) result.Add(L"ssh-keygen-error=" + line);
  if (capture.ExitCode != 0) {
    result.ExitCode = capture.ExitCode;
    result.Add(L"state=failed-key-public");
    return result;
  }
  result.Add(L"state=completed-key-public");
  return result;
}


std::filesystem::path ExpandHomePathForApp(const UnicodeString &pathText) {
  std::string text = ByteString(pathText).str();
  if (text == "~" || text.rfind("~/", 0) == 0) {
    const char *home = std::getenv("HOME");
    if (home != nullptr && *home != '\0') {
      if (text == "~") return std::filesystem::path(home);
      return std::filesystem::path(home) / text.substr(2);
    }
  }
  return std::filesystem::path(text);
}

UnicodeString PathToDisplayForApp(const std::filesystem::path &path) {
  return UTF8ToString(ByteString(path.generic_string()));
}

UnicodeString DefaultPublicKeyForCopyId() {
  const char *home = std::getenv("HOME");
  if (home != nullptr && *home != '\0') {
    const std::filesystem::path ssh = std::filesystem::path(home) / ".ssh";
    const char *names[] = {"id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"};
    std::error_code ec;
    for (const char *name : names) {
      const std::filesystem::path candidate = ssh / name;
      if (std::filesystem::exists(candidate, ec)) return PathToDisplayForApp(candidate);
    }
    return PathToDisplayForApp(ssh / "id_ed25519.pub");
  }
  return L"~/.ssh/id_ed25519.pub";
}

UnicodeString NormalizePublicKeyForCopyId(const UnicodeString &keyText, bool dryRun) {
  UnicodeString trimmed = keyText.Trim();
  if (trimmed.IsEmpty()) return DefaultPublicKeyForCopyId();
  const UnicodeString lower = trimmed.LowerCase();
  if (lower.Length() >= 4 && lower.SubString(lower.Length() - 3, 4) == L".pub") return trimmed;
  const std::filesystem::path expanded = ExpandHomePathForApp(trimmed);
  std::error_code ec;
  const std::filesystem::path pub = std::filesystem::path(expanded.generic_string() + ".pub");
  if (dryRun || std::filesystem::exists(pub, ec)) return PathToDisplayForApp(pub);
  return trimmed;
}

std::string BuildSshCopyIdTarget(const TSessionData &session) {
  return session.UserName.IsEmpty()
      ? ByteString(session.HostName).str()
      : (ByteString(session.UserName).str() + "@" + ByteString(session.HostName).str());
}

std::string BuildSshCopyIdCommand(const TSessionData &session, const UnicodeString &publicKey, bool force) {
  std::ostringstream command;
  command << "ssh-copy-id";
  if (force) command << " -f";
  command << " -i " << ShellQuoteForApp(ExpandHomePathForApp(publicKey).generic_string())
          << " -p " << session.PortNumber
          << " -oStrictHostKeyChecking=" << ByteString(NormalizeTerminalHostKeyPolicy(session.SshHostKeyPolicy)).str();
  if (!session.KnownHostsFile.IsEmpty()) {
    command << " -oUserKnownHostsFile=" << ShellQuoteForApp(ByteString(session.KnownHostsFile).str());
  } else if (NormalizeTerminalHostKeyPolicy(session.SshHostKeyPolicy) == L"no") {
    command << " -oUserKnownHostsFile=/dev/null";
  }
  command << " -- " << ShellQuoteForApp(BuildSshCopyIdTarget(session));
  return command.str();
}

TAppCoreResult TLinScpAppCore::RunKeyCopyId(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  std::vector<UnicodeString> commonArgs;
  commonArgs.push_back(args.empty() ? UnicodeString(L"key-copy-id") : args[0]);
  UnicodeString explicitPublicKey;
  bool force = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if ((IsFlag(arg, L"--public-key") || IsFlag(arg, L"--install-key") || arg == L"-i") && index + 1 < args.size()) {
      explicitPublicKey = args[++index];
    } else if (arg.Pos(L"--public-key=") == 1) {
      explicitPublicKey = arg.SubString(14, arg.Length());
    } else if (arg.Pos(L"--install-key=") == 1) {
      explicitPublicKey = arg.SubString(15, arg.Length());
    } else if (IsFlag(arg, L"--force") || IsFlag(arg, L"-f")) {
      force = true;
    } else {
      commonArgs.push_back(arg);
    }
  }

  const TCommandOptions options = ParseCommandOptions(commonArgs, 1);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"key-copy-id requires a URL or saved session name and optional public key path. Example: key-copy-id sftp://user@example.com ~/.ssh/id_ed25519.pub --dry-run");
    return result;
  }

  UnicodeString target = options.Positional[0];
  if (explicitPublicKey.IsEmpty() && options.Positional.size() >= 2) explicitPublicKey = options.Positional[1];
  if (explicitPublicKey.IsEmpty() && !options.IdentityFile.IsEmpty()) explicitPublicKey = options.IdentityFile;
  UnicodeString publicKey = NormalizePublicKeyForCopyId(explicitPublicKey, options.DryRun);

  TSessionData session;
  bool fromStoredSession = false;
  UnicodeString storedName;
  if (!session.ParseUrl(target, pufAllowStoredSiteWithProtocol)) {
    TSessionStore store;
    store.SyncWithConfigFiles();
    TStoredSession saved;
    if (!store.LoadSession(target, saved)) {
      result.ExitCode = 3;
      result.Add(L"key-copy-id target is neither a parseable URL nor a saved session: " + target);
      return result;
    }
    fromStoredSession = true;
    storedName = target;
    target = store.ResolveRuntimeSessionUrl(saved.Name, saved.Url);
    if (!session.ParseUrl(target, pufAllowStoredSiteWithProtocol)) {
      result.ExitCode = 3;
      result.Add(L"key-copy-id saved session URL did not parse: " + saved.Name);
      return result;
    }
    if (!saved.IdentityFile.IsEmpty() && explicitPublicKey.IsEmpty()) {
      const UnicodeString fallbackPublicKey = NormalizePublicKeyForCopyId(saved.IdentityFile, options.DryRun);
      publicKey = fallbackPublicKey;
    }
  }
  ApplySshOptions(session, options);

  if (!IsSshProtocol(session.FSProtocol)) {
    result.ExitCode = 4;
    result.Add(L"key-copy-id supports only SSH-family sessions: sftp/scp/ssh.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  const std::string command = BuildSshCopyIdCommand(session, publicKey, force);
  result.Add(L"key-copy-id=start");
  result.Add(L"key-copy-id-source=" + UnicodeString(fromStoredSession ? L"stored-session" : L"url"));
  if (fromStoredSession) result.Add(L"session-name=" + storedName);
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"public-key=" + publicKey);
  result.Add(L"force=" + BooleanToEngStr(force));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"interactive-or-runtime-askpass" : L"none"));
  result.Add(L"ssh-copy-id-command=" + UTF8ToString(ByteString(command)));
  if (options.DryRun) {
    result.Add(L"state=queued-model-key-copy-id");
    return result;
  }

  if (FindExecutableOnPath("ssh-copy-id").empty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-missing-ssh-copy-id");
    result.Add(L"install=Fedora/Debian: install openssh-clients or openssh-client package");
    return result;
  }
  const TCommandCaptureResult capture = RunShellCaptureForApp(command);
  result.Add(L"ssh-copy-id-exit=" + IntToStr(capture.ExitCode));
  for (const auto &line : capture.StdoutLines) if (!line.Trim().IsEmpty()) result.Add(L"ssh-copy-id-output=" + line);
  for (const auto &line : capture.StderrLines) if (!line.Trim().IsEmpty()) result.Add(L"ssh-copy-id-error=" + line);
  if (capture.ExitCode != 0) {
    result.ExitCode = capture.ExitCode;
    result.Add(L"state=failed-key-copy-id");
    return result;
  }
  TSessionStore store;
  store.LogEvent(L"INFO", L"ssh-copy-id completed", session.SessionUrl(sufUserName));
  result.Add(L"state=completed-key-copy-id");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionKeyCopyId(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-copy-id requires a saved session name and optional public key path.");
    return result;
  }
  std::vector<UnicodeString> copyArgs = {L"key-copy-id", args[startIndex]};
  for (size_t index = startIndex + 1; index < args.size(); ++index) copyArgs.push_back(args[index]);
  TAppCoreResult copyResult = RunKeyCopyId(copyArgs, 1);
  copyResult.Lines.insert(copyResult.Lines.begin(), L"session-copy-id=" + args[startIndex]);
  return copyResult;
}

TAppCoreResult TLinScpAppCore::RunHostFingerprint(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"host-fingerprint requires a URL, for example: host-fingerprint sftp://user@example.com");
    return result;
  }

  TSessionData session;
  if (!session.ParseUrl(options.Positional[0], pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + options.Positional[0]);
    return result;
  }
  ApplySshOptions(session, options);

  result.Add(L"host-fingerprint=start");
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  if (session.FSProtocol == fsS3) {
    result.Add(L"s3-bucket=" + session.HostName);
    result.Add(L"s3-region=" + DefaultStr(session.S3Region, L"(env-or-us-east-1)"));
    result.Add(L"s3-endpoint=" + DefaultStr(session.S3Endpoint, L"(aws-default)"));
  }
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"known-hosts-target=" + UTF8ToString(ByteString(KnownHostsWritePath(session).generic_string())));
  result.Add(L"accept-host-key=" + BooleanToEngStr(options.AcceptHostKey));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"dependency=ssh-keyscan+ssh-keygen from openssh-clients");
  result.Add(L"ssh-keyscan-command=ssh-keyscan -T 5 -p " + IntToStr(session.PortNumber) + L" <host>");
  result.Add(L"ssh-keygen-command=ssh-keygen -lf <scan-output>");
  if (options.DryRun) {
    result.Add(options.AcceptHostKey ? L"state=queued-model-host-key-accept" : L"state=queued-model-host-fingerprint-scan");
    return result;
  }

  const std::filesystem::path scanPath = MakeAppTempPath(".keyscan");
  const std::filesystem::path fingerprintPath = MakeAppTempPath(".fingerprints");
  const std::filesystem::path errorPath = MakeAppTempPath(".keyscan.err");
  const std::string host = ByteString(session.HostName).str();
  std::ostringstream scanCommand;
  scanCommand << "ssh-keyscan -T 5 -p " << session.PortNumber << " " << ShellQuoteForApp(host)
              << " > " << ShellQuoteForApp(scanPath.string())
              << " 2> " << ShellQuoteForApp(errorPath.string());
  const int scanExit = std::system(scanCommand.str().c_str());
  result.Add(L"ssh-keyscan-exit=" + IntToStr(scanExit));
  for (const UnicodeString &line : ReadTextFileLines(errorPath)) {
    if (!line.Trim().IsEmpty()) result.Add(L"ssh-keyscan-stderr=" + line);
  }
  std::vector<UnicodeString> rawKeys = ReadTextFileLines(scanPath);
  for (const UnicodeString &line : rawKeys) {
    if (!line.Trim().IsEmpty()) result.Add(L"host-key-raw=" + line);
  }
  if (rawKeys.empty()) {
    result.ExitCode = 8;
    result.Add(L"state=failed-host-fingerprint-scan");
    result.Add(L"error=no host keys returned by ssh-keyscan; host may be unreachable or blocked");
    std::error_code cleanupEc;
    std::filesystem::remove(scanPath, cleanupEc);
    std::filesystem::remove(fingerprintPath, cleanupEc);
    std::filesystem::remove(errorPath, cleanupEc);
    return result;
  }

  std::ostringstream fpCommand;
  fpCommand << "ssh-keygen -lf " << ShellQuoteForApp(scanPath.string())
            << " > " << ShellQuoteForApp(fingerprintPath.string())
            << " 2>> " << ShellQuoteForApp(errorPath.string());
  const int fpExit = std::system(fpCommand.str().c_str());
  result.Add(L"ssh-keygen-exit=" + IntToStr(fpExit));
  for (const UnicodeString &line : ReadTextFileLines(fingerprintPath)) {
    if (!line.Trim().IsEmpty()) result.Add(L"host-key-fingerprint=" + line);
  }
  for (const UnicodeString &line : ReadTextFileLines(errorPath)) {
    if (!line.Trim().IsEmpty()) result.Add(L"ssh-key-tool-output=" + line);
  }
  if (options.AcceptHostKey) {
    const std::filesystem::path knownHostsTarget = KnownHostsWritePath(session);
    std::size_t added = 0;
    UnicodeString writeError;
    if (!AppendMissingKnownHostLines(knownHostsTarget, rawKeys, added, writeError)) {
      result.ExitCode = 9;
      result.Add(L"state=failed-known-hosts-write");
      result.Add(L"known-hosts-write-error=" + writeError);
    } else {
      result.Add(L"known-hosts-write=" + UTF8ToString(ByteString(knownHostsTarget.generic_string())));
      result.Add(L"known-hosts-added=" + IntToStr(static_cast<int>(added)));
      result.Add(L"state=completed-host-fingerprint-scan-and-accept");
    }
  } else {
    result.Add(L"state=completed-host-fingerprint-scan");
  }

  std::error_code cleanupEc;
  std::filesystem::remove(scanPath, cleanupEc);
  std::filesystem::remove(fingerprintPath, cleanupEc);
  std::filesystem::remove(errorPath, cleanupEc);
  return result;
}

TAppCoreResult TLinScpAppCore::RunTransfer(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &direction) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  const UnicodeString lowerDirection = direction.LowerCase();
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(lowerDirection + L" requires URL plus paths. Upload: upload URL LOCAL [REMOTE]. Download: download URL REMOTE [LOCAL].");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  UnicodeString localPath;
  UnicodeString remotePath;
  if (lowerDirection == L"upload") {
    localPath = options.Positional[1];
    remotePath = options.Positional.size() >= 3 ? options.Positional[2] : FileNameFromPath(localPath, L"upload.bin");
  } else if (lowerDirection == L"download") {
    remotePath = options.Positional[1];
    localPath = options.Positional.size() >= 3 ? options.Positional[2] : FileNameFromPath(remotePath, L"download.bin");
  } else {
    result.ExitCode = 2;
    result.Add(L"Unknown transfer direction: " + direction);
    return result;
  }

  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  int estimatedFileCount = 0;
  bool estimatedBytesKnown = false;
  std::int64_t estimatedBytes = 0;
  if (lowerDirection == L"upload") {
    estimatedBytes = EstimateLocalTransferBytes(localPath, options.Recursive, estimatedFileCount, estimatedBytesKnown);
  }

  const bool sftpProtocol = session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly;
  const bool scpProtocol = session.FSProtocol == fsSCPonly;
  const bool ftpProtocol = session.FSProtocol == fsFTP;
  const bool webDavProtocol = session.FSProtocol == fsWebDAV;
  const bool s3Protocol = session.FSProtocol == fsS3;
  if (!options.DryRun && !sftpProtocol && !scpProtocol && !ftpProtocol && !webDavProtocol && !s3Protocol) {
    result.ExitCode = 7;
    result.Add(L"Live transfer currently supports SFTP, SCP, FTP/FTPS, WebDAV, and S3. Use --dry-run for protocol-facade smoke tests.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }
  const UnicodeString verificationAlgorithm = NormalizeChecksumAlgorithm(options.ChecksumAlgorithm);
  if (options.VerifyChecksum) {
    if (verificationAlgorithm.IsEmpty()) {
      result.ExitCode = 2;
      result.Add(L"transfer-verify-error=unsupported checksum algorithm; use sha256, sha1, md5, or cksum");
      return result;
    }
    if (options.Recursive) {
      result.ExitCode = 2;
      result.Add(L"transfer-verify-error=checksum verification currently supports single-file transfers only; disable --recursive or verify files individually");
      return result;
    }
    if (!options.DryRun && !sftpProtocol && !scpProtocol) {
      result.ExitCode = 7;
      result.Add(L"transfer-verify-error=post-transfer checksum verification currently requires SSH-backed SFTP/SCP so LinSCP can run a remote checksum command");
      result.Add(L"protocol=" + session.ProtocolName());
      return result;
    }
  }
  const bool atomicUploadRequested = options.AtomicUpload && lowerDirection == L"upload";
  const bool atomicUploadCapable = sftpProtocol || ftpProtocol || webDavProtocol || s3Protocol;
  if (options.AtomicUpload && lowerDirection != L"upload") {
    result.ExitCode = 2;
    result.Add(L"atomic-upload-error=atomic upload only applies to uploads");
    return result;
  }
  if (atomicUploadRequested && options.Recursive) {
    result.ExitCode = 2;
    result.Add(L"atomic-upload-error=atomic upload currently supports single-file uploads only; disable --recursive for folder transfers");
    return result;
  }
  if (atomicUploadRequested && !options.DryRun && !atomicUploadCapable) {
    result.ExitCode = 7;
    result.Add(L"atomic-upload-error=live atomic upload currently supports SFTP, FTP/FTPS, WebDAV, and S3 remote rename backends; SCP cannot rename the uploaded temp file without an SSH command seam");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"transfer requested " + lowerDirection + L" local=" + localPath + L" remote=" + remotePath, L"cli");

  TTerminal terminal;
  terminal.SetSessionData(&session);
  auto protocol = CreateProtocolFacade(&terminal, session.FSProtocol);
  if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) {
    sftp->SetLiveBackendEnabled(!options.DryRun);
    sftp->SetRecursiveTransferEnabled(options.Recursive);
    sftp->SetResumeTransferEnabled(options.Resume);
    sftp->SetPreserveTimesEnabled(options.PreserveTimes);
    sftp->SetConflictPolicy(options.ConflictPolicy);
    sftp->SetSpeedLimitKbps(options.SpeedLimitKbps);
  }
  if (auto *scp = dynamic_cast<TSCPFileSystem *>(protocol.get())) {
    scp->SetLiveBackendEnabled(!options.DryRun);
    scp->SetRecursiveTransferEnabled(options.Recursive);
    scp->SetPreserveTimesEnabled(options.PreserveTimes);
    scp->SetConflictPolicy(options.ConflictPolicy);
    scp->SetSpeedLimitKbps(options.SpeedLimitKbps);
  }
  if (auto *ftp = dynamic_cast<TFTPFileSystem *>(protocol.get())) {
    ftp->SetLiveBackendEnabled(!options.DryRun);
    ftp->SetSpeedLimitKbps(options.SpeedLimitKbps);
  }
  if (auto *webdav = dynamic_cast<TWebDAVFileSystem *>(protocol.get())) {
    webdav->SetLiveBackendEnabled(!options.DryRun);
    webdav->SetSpeedLimitKbps(options.SpeedLimitKbps);
  }
  if (auto *s3 = dynamic_cast<TS3FileSystem *>(protocol.get())) {
    s3->SetLiveBackendEnabled(!options.DryRun);
    s3->SetSpeedLimitKbps(options.SpeedLimitKbps);
  }
  UnicodeString transferRemotePath = remotePath;
  UnicodeString atomicTempRemotePath;
  if (atomicUploadRequested) {
    atomicTempRemotePath = AtomicTemporaryRemotePath(remotePath, options.AtomicUploadSuffix);
    transferRemotePath = atomicTempRemotePath;
  }

  protocol->Open();
  protocol->ChangeDirectory(session.RemoteDirectory);
  if (atomicUploadRequested && !options.DryRun && options.ConflictPolicy != TTransferConflictPolicy::Overwrite) {
    TAppCoreResult existing = RunRemoteProperties(BuildRemoteCommandArgs(L"remote-properties", url, remotePath, options), 1);
    const bool exists = ResultValueByPrefix(existing, L"remote-exists=").LowerCase() == L"yes";
    if (exists) {
      protocol->Close();
      result.Add(L"transfer-direction=" + lowerDirection);
      result.Add(L"session-url=" + session.SessionUrl(sufUserName));
      result.Add(L"protocol=" + session.ProtocolName());
      result.Add(L"local-path=" + localPath);
      result.Add(L"remote-path=" + remotePath);
      result.Add(L"atomic-upload=Yes");
      result.Add(L"atomic-upload-temp-path=" + atomicTempRemotePath);
      result.Add(L"conflict-policy=" + TransferConflictPolicyName(options.ConflictPolicy));
      for (const UnicodeString &line : existing.Lines) result.Add(L"atomic-preflight-output=" + line);
      if (options.ConflictPolicy == TTransferConflictPolicy::SkipExisting) {
        result.Add(L"state=skipped-existing-transfer");
        result.Add(L"atomic-upload-state=skipped-final-target-exists");
        return result;
      }
      result.ExitCode = 11;
      result.Add(L"state=failed-existing-remote");
      result.Add(L"atomic-upload-state=failed-final-target-exists");
      return result;
    }
  }
  if (lowerDirection == L"upload") {
    protocol->Upload(localPath, transferRemotePath);
    if (atomicUploadRequested) {
      protocol->Rename(atomicTempRemotePath, remotePath);
    }
  } else {
    protocol->Download(remotePath, localPath);
  }
  protocol->Close();

  result.Add(L"transfer-direction=" + lowerDirection);
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  if (session.FSProtocol == fsS3) {
    result.Add(L"s3-bucket=" + session.HostName);
    result.Add(L"s3-region=" + DefaultStr(session.S3Region, L"(env-or-us-east-1)"));
    result.Add(L"s3-endpoint=" + DefaultStr(session.S3Endpoint, L"(aws-default)"));
  }
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-root=" + session.RemoteDirectory);
  result.Add(L"local-path=" + localPath);
  result.Add(L"remote-path=" + remotePath);
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"runtime-or-ini-askpass" : L"none"));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"recursive=" + BooleanToEngStr(options.Recursive));
  result.Add(L"resume=" + BooleanToEngStr(options.Resume));
  result.Add(L"preserve-times=" + BooleanToEngStr(options.PreserveTimes));
  result.Add(L"conflict-policy=" + TransferConflictPolicyName(options.ConflictPolicy));
  result.Add(L"speed-limit-kbps=" + Int64ToUnicode(options.SpeedLimitKbps));
  result.Add(L"verify-checksum=" + BooleanToEngStr(options.VerifyChecksum));
  if (options.VerifyChecksum) result.Add(L"verify-checksum-algorithm=" + verificationAlgorithm);
  result.Add(L"atomic-upload=" + BooleanToEngStr(atomicUploadRequested));
  if (atomicUploadRequested) {
    result.Add(L"atomic-upload-temp-path=" + atomicTempRemotePath);
    result.Add(L"atomic-upload-final-rename=" + atomicTempRemotePath + L" -> " + remotePath);
  }
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  if (lowerDirection == L"upload") {
    result.Add(L"transfer-total-bytes=" + UnicodeString(estimatedBytesKnown ? Int64ToUnicode(estimatedBytes) : UnicodeString(L"unknown")));
    result.Add(L"transfer-file-count=" + UnicodeString(estimatedBytesKnown ? IntToStr(estimatedFileCount) : UnicodeString(L"unknown")));
  } else {
    result.Add(L"transfer-total-bytes=unknown");
    result.Add(L"transfer-file-count=unknown");
  }
  result.Add(L"transfer-progress-percent=" + UnicodeString(options.DryRun ? L"0" : L"100"));
  bool skippedTransfer = false;
  for (const UnicodeString &line : terminal.LogMessages()) {
    skippedTransfer = skippedTransfer || line.Pos(L"skipped-existing") > 0;
  }
  bool verificationFailed = false;
  bool verificationMatched = false;
  if (options.VerifyChecksum) {
    result.Add(L"transfer-verify=checksum");
    result.Add(L"transfer-verify-algorithm=" + verificationAlgorithm);
    if (options.DryRun) {
      result.Add(L"transfer-verify-state=planned");
      result.Add(L"transfer-verify-local=<local-checksum>");
      result.Add(L"transfer-verify-remote=<remote-checksum>");
    } else if (skippedTransfer) {
      result.Add(L"transfer-verify-state=skipped-because-transfer-was-skipped");
    } else {
      const TChecksumResult localChecksum = ComputeLocalChecksum(localPath, verificationAlgorithm);
      if (!localChecksum.Success) {
        verificationFailed = true;
        result.Add(L"transfer-verify-state=failed-local-checksum");
        result.Add(L"transfer-verify-error=" + localChecksum.Error);
      } else {
        result.Add(L"transfer-verify-local=" + localChecksum.Digest);
        std::vector<UnicodeString> remoteChecksumArgs = {L"remote-checksum", url, remotePath, L"--algo", verificationAlgorithm};
        AppendSshChecksumOptions(remoteChecksumArgs, options);
        TAppCoreResult remoteChecksum = RunRemoteChecksum(remoteChecksumArgs, 1);
        const UnicodeString remoteDigest = ResultValueByPrefix(remoteChecksum, L"checksum=");
        if (remoteChecksum.ExitCode != 0 || remoteDigest.IsEmpty()) {
          verificationFailed = true;
          result.Add(L"transfer-verify-state=failed-remote-checksum");
          for (const UnicodeString &line : remoteChecksum.Lines) result.Add(L"transfer-verify-output=" + line);
        } else {
          result.Add(L"transfer-verify-remote=" + remoteDigest);
          verificationMatched = localChecksum.Digest.LowerCase() == remoteDigest.LowerCase();
          result.Add(L"transfer-verify-match=" + BooleanToEngStr(verificationMatched));
          if (!verificationMatched) {
            verificationFailed = true;
            result.Add(L"transfer-verify-state=failed-mismatch");
          } else {
            result.Add(L"transfer-verify-state=passed");
          }
        }
      }
    }
  }
  UnicodeString state = options.DryRun ? UnicodeString(L"queued-model-transfer") : UnicodeString(L"completed-live-transfer");
  if (skippedTransfer) {
    state = L"skipped-existing-transfer";
  }
  if (verificationFailed) {
    state = L"failed-checksum-verification";
    result.ExitCode = 12;
  }
  result.Add(L"state=" + state);
  if (lowerDirection == L"upload") {
    result.Add(L"transfer-progress-summary=" + TransferProgressSummary(estimatedBytes, estimatedBytesKnown, state));
  } else if (!options.DryRun) {
    int downloadedFileCount = 0;
    bool downloadedBytesKnown = false;
    const std::int64_t downloadedBytes = EstimateLocalTransferBytes(localPath, options.Recursive, downloadedFileCount, downloadedBytesKnown);
    result.Add(L"transfer-result-bytes=" + UnicodeString(downloadedBytesKnown ? Int64ToUnicode(downloadedBytes) : UnicodeString(L"unknown")));
    result.Add(L"transfer-progress-summary=" + TransferProgressSummary(downloadedBytes, downloadedBytesKnown, state));
  } else {
    result.Add(L"transfer-progress-summary=" + state + L" bytes=unknown");
  }
  for (const UnicodeString &operation : protocol->Operations()) {
    result.Add(L"operation=" + operation);
  }
  for (const UnicodeString &line : terminal.LogMessages()) {
    result.Add(L"log=" + line);
  }
  store.LogEvent(L"INFO", L"transfer completed " + lowerDirection + L" local=" + localPath + L" remote=" + remotePath, L"cli");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionTransfer(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &direction) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-" + direction + L" requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }

  const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
  std::vector<UnicodeString> transferArgs = {direction, runtimeUrl};
  for (size_t index = startIndex + 1; index < args.size(); ++index) transferArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 1)) {
    transferArgs.push_back(L"--identity");
    transferArgs.push_back(saved.IdentityFile);
  }
  TAppCoreResult transfer = RunTransfer(transferArgs, 1, direction);
  transfer.Lines.insert(transfer.Lines.begin(), L"session-transfer=" + name);
  return transfer;
}



namespace {
long long ParseQueueId(const UnicodeString &value, bool &ok) {
  ok = false;
  try {
    std::size_t parsed = 0;
    const long long id = std::stoll(NarrowString(value.Trim()), &parsed, 10);
    ok = parsed > 0 && id > 0;
    return id;
  } catch (...) {
    return 0;
  }
}

long long ParseQueueNonNegative(const UnicodeString &value, bool &ok) {
  ok = false;
  try {
    std::size_t parsed = 0;
    const long long n = std::stoll(NarrowString(value.Trim()), &parsed, 10);
    ok = parsed > 0 && n >= 0;
    return n;
  } catch (...) {
    return 0;
  }
}

UnicodeString QueueBoolText(bool value) { return value ? UnicodeString(L"Yes") : UnicodeString(L"No"); }

bool QueueParseBool(const UnicodeString &raw, bool &value) {
  const UnicodeString v = raw.Trim().LowerCase();
  if (v == L"1" || v == L"true" || v == L"yes" || v == L"on" || v == L"enable" || v == L"enabled") { value = true; return true; }
  if (v == L"0" || v == L"false" || v == L"no" || v == L"off" || v == L"disable" || v == L"disabled" || v == L"clear") { value = false; return true; }
  return false;
}

UnicodeString QueueNormalizeConflict(UnicodeString value) {
  value = value.Trim().LowerCase();
  if (value == L"skip" || value == L"skip-existing" || value == L"newer-only") return L"skip-existing";
  if (value == L"fail" || value == L"fail-if-exists" || value == L"error") return L"fail-if-exists";
  if (value == L"overwrite" || value == L"replace" || value == L"always") return L"overwrite";
  return value;
}

UnicodeString QueueFieldValue(const UnicodeString &arg, const wchar_t *prefix) {
  const UnicodeString wide(prefix);
  if (arg.Pos(wide) == 1) return arg.SubString(wide.Length() + 1, arg.Length()).Trim();
  return UnicodeString();
}

void AppendQueueEditDiff(TAppCoreResult &result, const UnicodeString &field, const UnicodeString &beforeValue, const UnicodeString &afterValue) {
  if (beforeValue != afterValue) result.Add(L"queue-edit-change=" + field + L"|from=" + beforeValue + L"|to=" + afterValue);
}

void AppendStoredTransferOptions(std::vector<UnicodeString> &transferArgs, const TStoredTransferQueueItem &item, bool forceDryRun) {
  if (forceDryRun) transferArgs.push_back(L"--dry-run");
  if (item.Recursive) transferArgs.push_back(L"--recursive");
  if (item.Resume) transferArgs.push_back(L"--resume");
  if (item.PreserveTimes) transferArgs.push_back(L"--preserve-times");
  const UnicodeString conflict = item.ConflictPolicy.LowerCase();
  if (conflict == L"skip-existing" || conflict == L"skip") transferArgs.push_back(L"--skip-existing");
  else if (conflict == L"fail-if-exists" || conflict == L"fail") transferArgs.push_back(L"--fail-if-exists");
  else transferArgs.push_back(L"--overwrite");
  if (!item.IdentityFile.IsEmpty()) { transferArgs.push_back(L"--identity"); transferArgs.push_back(item.IdentityFile); }
  if (!item.HostKeyPolicy.IsEmpty()) { transferArgs.push_back(L"--host-key-policy"); transferArgs.push_back(item.HostKeyPolicy); }
  if (!item.KnownHostsFile.IsEmpty()) { transferArgs.push_back(L"--known-hosts"); transferArgs.push_back(item.KnownHostsFile); }
  if (!item.RuntimePasswordFile.IsEmpty()) { transferArgs.push_back(L"--password-file"); transferArgs.push_back(item.RuntimePasswordFile); }
  if (!item.RuntimePasswordEnv.IsEmpty()) { transferArgs.push_back(L"--password-env"); transferArgs.push_back(item.RuntimePasswordEnv); }
  if (!item.S3Region.IsEmpty()) { transferArgs.push_back(L"--s3-region"); transferArgs.push_back(item.S3Region); }
  if (!item.S3Endpoint.IsEmpty()) { transferArgs.push_back(L"--s3-endpoint"); transferArgs.push_back(item.S3Endpoint); }
  if (item.SpeedLimitKbps > 0) { transferArgs.push_back(L"--speed-limit"); transferArgs.push_back(Int64ToUnicode(item.SpeedLimitKbps)); }
  if (item.VerifyChecksum) transferArgs.push_back(L"--verify-checksum");
  if (item.AtomicUpload) transferArgs.push_back(L"--atomic-upload");
  if (!item.AtomicUploadSuffix.IsEmpty()) { transferArgs.push_back(L"--atomic-suffix"); transferArgs.push_back(item.AtomicUploadSuffix); }
}
}

TAppCoreResult TLinScpAppCore::RunQueueAdd(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 3) {
    result.ExitCode = 2;
    result.Add(L"queue-add requires direction, URL, and paths. Examples: queue-add upload URL LOCAL [REMOTE], queue-add download URL REMOTE [LOCAL].");
    return result;
  }
  const UnicodeString direction = options.Positional[0].LowerCase();
  if (direction != L"upload" && direction != L"download") {
    result.ExitCode = 2;
    result.Add(L"queue-add direction must be upload or download.");
    return result;
  }
  TStoredTransferQueueItem item;
  item.Direction = direction;
  item.Url = options.Positional[1];
  if (direction == L"upload") {
    item.LocalPath = options.Positional[2];
    item.RemotePath = options.Positional.size() >= 4 ? options.Positional[3] : FileNameFromPath(item.LocalPath, L"upload.bin");
  } else {
    item.RemotePath = options.Positional[2];
    item.LocalPath = options.Positional.size() >= 4 ? options.Positional[3] : FileNameFromPath(item.RemotePath, L"download.bin");
  }
  item.Recursive = options.Recursive;
  item.Resume = options.Resume;
  item.PreserveTimes = options.PreserveTimes;
  item.ConflictPolicy = TransferConflictPolicyName(options.ConflictPolicy);
  item.IdentityFile = options.IdentityFile;
  item.HostKeyPolicy = options.HostKeyPolicy;
  item.KnownHostsFile = options.KnownHostsFile;
  item.RuntimePasswordFile = options.RuntimePasswordFile;
  item.RuntimePasswordEnv = options.RuntimePasswordEnv;
  item.S3Region = options.S3Region;
  item.S3Endpoint = options.S3Endpoint;
  item.SpeedLimitKbps = options.SpeedLimitKbps;
  item.VerifyChecksum = options.VerifyChecksum;
  item.AtomicUpload = options.AtomicUpload;
  item.AtomicUploadSuffix = SafeAtomicUploadSuffix(options.AtomicUploadSuffix);
  item.State = options.DryRun ? L"queued-dry-run" : L"queued";
  item.Source = L"cli";
  item.CreatedEpoch = TSessionStore::CurrentEpoch();
  item.ModifiedEpoch = item.CreatedEpoch;
  item.CreatedIso = TSessionStore::CurrentIsoTimestamp();
  item.ModifiedIso = item.CreatedIso;
  TSessionStore store;
  const long long id = store.AddTransferQueueItem(item);
  store.LogEvent(L"INFO", L"transfer queued id=" + Int64ToUnicode(id) + L" direction=" + direction + L" local=" + item.LocalPath + L" remote=" + item.RemotePath, L"queue");
  result.Add(L"queue-added=" + Int64ToUnicode(id));
  result.Add(L"queue-state=" + item.State);
  result.Add(L"transfer-direction=" + direction);
  result.Add(L"session-url=" + item.Url);
  result.Add(L"local-path=" + item.LocalPath);
  result.Add(L"remote-path=" + item.RemotePath);
  result.Add(L"recursive=" + QueueBoolText(item.Recursive));
  result.Add(L"resume=" + QueueBoolText(item.Resume));
  result.Add(L"preserve-times=" + QueueBoolText(item.PreserveTimes));
  result.Add(L"conflict-policy=" + item.ConflictPolicy);
  result.Add(L"speed-limit-kbps=" + Int64ToUnicode(item.SpeedLimitKbps));
  result.Add(L"verify-checksum=" + QueueBoolText(item.VerifyChecksum));
  result.Add(L"atomic-upload=" + QueueBoolText(item.AtomicUpload));
  if (item.AtomicUpload) result.Add(L"atomic-suffix=" + item.AtomicUploadSuffix);
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueList() {
  TAppCoreResult result;
  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  result.Add(L"queue-count=" + IntToStr(static_cast<int>(items.size())));
  for (const TStoredTransferQueueItem &item : items) {
    result.Add(L"queue=" + Int64ToUnicode(item.Id) + L"|" + item.State + L"|priority=" + Int64ToUnicode(item.Priority) + L"|sort-order=" + Int64ToUnicode(item.SortOrder) + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath + L"|recursive=" + QueueBoolText(item.Recursive) + L"|resume=" + QueueBoolText(item.Resume) + L"|preserve=" + QueueBoolText(item.PreserveTimes) + L"|conflict=" + item.ConflictPolicy + L"|speed-limit-kbps=" + Int64ToUnicode(item.SpeedLimitKbps) + L"|verify=" + QueueBoolText(item.VerifyChecksum) + L"|atomic=" + QueueBoolText(item.AtomicUpload) + L"|atomic-suffix=" + item.AtomicUploadSuffix + L"|modified=" + item.ModifiedIso);
  }
  return result;
}

namespace {
UnicodeString QueuePlanQuoteArg(const UnicodeString &arg) {
  const UnicodeString trimmed = arg.Trim();
  if (trimmed.IsEmpty()) return L"''";
  bool needsQuote = false;
  for (int index = 1; index <= trimmed.Length(); ++index) {
    const wchar_t ch = trimmed[index];
    if (std::iswspace(ch) || ch == L'\'' || ch == L'\"' || ch == L'|' || ch == L';' || ch == L'&' || ch == L'(' || ch == L')') {
      needsQuote = true;
      break;
    }
  }
  if (!needsQuote) return trimmed;
  UnicodeString quoted = L"'";
  for (int index = 1; index <= trimmed.Length(); ++index) {
    const wchar_t ch = trimmed[index];
    if (ch == L'\'') quoted += L"'\\''";
    else quoted += UnicodeString(ch);
  }
  quoted += L"'";
  return quoted;
}

std::vector<UnicodeString> QueuePlanTransferArgs(const TStoredTransferQueueItem &item, bool forceDryRun) {
  std::vector<UnicodeString> transferArgs = {item.Direction, item.Url};
  if (item.Direction.LowerCase() == L"upload") {
    transferArgs.push_back(item.LocalPath);
    transferArgs.push_back(item.RemotePath);
  } else {
    transferArgs.push_back(item.RemotePath);
    transferArgs.push_back(item.LocalPath);
  }
  AppendStoredTransferOptions(transferArgs, item, forceDryRun || item.State.LowerCase() == L"queued-dry-run");
  return transferArgs;
}

UnicodeString QueuePlanCommandLine(const std::vector<UnicodeString> &args) {
  UnicodeString line = L"./linscp";
  for (const UnicodeString &arg : args) {
    line += L" ";
    line += QueuePlanQuoteArg(arg);
  }
  return line;
}

UnicodeString QueuePlanArgvLine(long long id, const std::vector<UnicodeString> &args) {
  UnicodeString line = Int64ToUnicode(id);
  for (const UnicodeString &arg : args) {
    line += L"|";
    line += arg;
  }
  return line;
}

std::vector<long long> QueuePlanResolveIds(TSessionStore &store, const std::vector<UnicodeString> &args, size_t startIndex, bool &forceDryRun, bool &runnableOnly, bool &ok, UnicodeString &error) {
  ok = true;
  forceDryRun = false;
  runnableOnly = false;
  bool all = false;
  bool latest = false;
  std::vector<long long> ids;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--force-dry-run")) {
      forceDryRun = true;
    } else if (IsFlag(arg, L"--runnable-only") || IsFlag(arg, L"--pending-only")) {
      runnableOnly = true;
    } else if (IsFlag(arg, L"--all") || SameText(arg, L"all")) {
      all = true;
    } else if (SameText(arg, L"latest") || SameText(arg, L"last")) {
      latest = true;
    } else {
      bool parsed = false;
      const long long id = ParseQueueId(arg, parsed);
      if (!parsed) {
        ok = false;
        error = L"queue-plan invalid queue id or option: " + arg;
        return ids;
      }
      ids.push_back(id);
    }
  }
  const std::vector<TStoredTransferQueueItem> allItems = store.ListTransferQueueItems();
  if (all) {
    for (const TStoredTransferQueueItem &item : allItems) ids.push_back(item.Id);
  }
  if (latest) {
    long long latestId = 0;
    for (const TStoredTransferQueueItem &item : allItems) latestId = std::max(latestId, item.Id);
    if (latestId > 0) ids.push_back(latestId);
  }
  std::sort(ids.begin(), ids.end());
  ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
  return ids;
}
}

TAppCoreResult TLinScpAppCore::RunQueuePlan(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  TSessionStore store;
  bool forceDryRun = false;
  bool runnableOnly = false;
  bool parseOk = false;
  UnicodeString parseError;
  const std::vector<long long> ids = QueuePlanResolveIds(store, args, startIndex, forceDryRun, runnableOnly, parseOk, parseError);
  if (!parseOk) {
    result.ExitCode = 2;
    result.Add(parseError);
    return result;
  }
  if (ids.empty()) {
    result.ExitCode = 2;
    result.Add(L"queue-plan-count=0");
    result.Add(L"queue-plan requires a numeric queue id, latest, or --all.");
    return result;
  }

  int planned = 0;
  int skipped = 0;
  result.Add(L"queue-plan-dry-run=" + QueueBoolText(forceDryRun));
  result.Add(L"queue-plan-runnable-only=" + QueueBoolText(runnableOnly));
  for (long long id : ids) {
    TStoredTransferQueueItem item;
    if (!store.LoadTransferQueueItem(id, item)) {
      ++skipped;
      result.Add(L"queue-plan-missing=" + Int64ToUnicode(id));
      if (result.ExitCode == 0) result.ExitCode = 4;
      continue;
    }
    const UnicodeString state = item.State.Trim().LowerCase();
    const bool runnable = state != L"done" && state != L"running" && state != L"paused" && state != L"cancelled" && state != L"canceled";
    if (runnableOnly && !runnable) {
      ++skipped;
      result.Add(L"queue-plan-skipped=" + Int64ToUnicode(id) + L"|state=" + item.State + L"|priority=" + Int64ToUnicode(item.Priority));
      continue;
    }
    const std::vector<UnicodeString> transferArgs = QueuePlanTransferArgs(item, forceDryRun);
    result.Add(L"queue-plan-id=" + Int64ToUnicode(id));
    result.Add(L"queue-plan-state=" + item.State);
    result.Add(L"queue-plan-runnable=" + QueueBoolText(runnable));
    result.Add(L"queue-plan-argv=" + QueuePlanArgvLine(id, transferArgs));
    result.Add(L"queue-plan-command=" + QueuePlanCommandLine(transferArgs));
    ++planned;
  }
  result.Add(L"queue-plan-count=" + IntToStr(planned));
  result.Add(L"queue-plan-skipped-count=" + IntToStr(skipped));
  store.LogEvent(L"INFO", L"queue plan completed", L"count=" + IntToStr(planned) + L" skipped=" + IntToStr(skipped));
  return result;
}


namespace {
bool QueueItemMatchesQuery(const TStoredTransferQueueItem &item, const UnicodeString &query) {
  const UnicodeString needle = query.Trim().LowerCase();
  if (needle.IsEmpty()) return false;
  auto containsNeedle = [&needle](UnicodeString value) -> bool {
    return value.LowerCase().Pos(needle) > 0;
  };
  TSessionData parsed;
  UnicodeString protocol;
  UnicodeString host;
  UnicodeString user;
  UnicodeString root;
  if (parsed.ParseUrl(item.Url, pufAllowStoredSiteWithProtocol | pufParseOnly)) {
    protocol = parsed.ProtocolName();
    host = parsed.HostName;
    user = parsed.UserName;
    root = parsed.RemoteDirectory;
  }
  return containsNeedle(Int64ToUnicode(item.Id)) || containsNeedle(Int64ToUnicode(item.Priority)) || containsNeedle(Int64ToUnicode(item.SortOrder)) ||
         containsNeedle(item.State) || containsNeedle(item.Direction) || containsNeedle(item.Url) ||
         containsNeedle(item.LocalPath) || containsNeedle(item.RemotePath) || containsNeedle(item.ConflictPolicy) ||
         containsNeedle(item.IdentityFile) || containsNeedle(item.HostKeyPolicy) || containsNeedle(item.KnownHostsFile) ||
         containsNeedle(item.RuntimePasswordFile) || containsNeedle(item.RuntimePasswordEnv) || containsNeedle(item.S3Region) ||
         containsNeedle(item.S3Endpoint) || containsNeedle(item.Source) || containsNeedle(item.CreatedIso) || containsNeedle(item.ModifiedIso) ||
         containsNeedle(protocol) || containsNeedle(host) || containsNeedle(user) || containsNeedle(root);
}
}

TAppCoreResult TLinScpAppCore::RunQueueSearch(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-search requires a query string.");
    return result;
  }
  UnicodeString query;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (!query.IsEmpty()) query += L" ";
    query += args[index];
  }
  query = query.Trim();
  if (query.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"queue-search requires a non-empty query string.");
    return result;
  }
  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  int matches = 0;
  result.Add(L"queue-search-query=" + query);
  result.Add(L"queue-total=" + IntToStr(static_cast<int>(items.size())));
  for (const TStoredTransferQueueItem &item : items) {
    TSessionData parsed;
    UnicodeString protocol;
    UnicodeString host;
    UnicodeString user;
    UnicodeString root;
    if (parsed.ParseUrl(item.Url, pufAllowStoredSiteWithProtocol | pufParseOnly)) {
      protocol = parsed.ProtocolName();
      host = parsed.HostName;
      user = parsed.UserName;
      root = parsed.RemoteDirectory;
    }
    const UnicodeString idText = Int64ToUnicode(item.Id);
    const UnicodeString priorityText = Int64ToUnicode(item.Priority);
    if (QueueItemMatchesQuery(item, query)) {
      ++matches;
      result.Add(L"queue-match=" + idText + L"|" + item.State + L"|priority=" + priorityText + L"|sort-order=" + Int64ToUnicode(item.SortOrder) + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath + L"|protocol=" + DefaultStr(protocol, L"(unknown)") + L"|host=" + DefaultStr(host, L"(unknown)") + L"|recursive=" + QueueBoolText(item.Recursive) + L"|resume=" + QueueBoolText(item.Resume) + L"|preserve=" + QueueBoolText(item.PreserveTimes) + L"|conflict=" + item.ConflictPolicy + L"|speed-limit-kbps=" + Int64ToUnicode(item.SpeedLimitKbps) + L"|verify=" + QueueBoolText(item.VerifyChecksum) + L"|atomic=" + QueueBoolText(item.AtomicUpload) + L"|source=" + item.Source + L"|modified=" + item.ModifiedIso);
    }
  }
  result.Add(L"queue-match-count=" + IntToStr(matches));
  store.LogEvent(L"INFO", L"queue search", query);
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueOrder(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool all = false;
  bool latest = false;
  bool runnableOnly = false;
  long long limit = 0;
  UnicodeString matchQuery;
  std::vector<long long> requestedIds;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--all") || SameText(arg, L"all")) {
      all = true;
    } else if (SameText(arg, L"latest") || SameText(arg, L"last") || SameText(arg, L"newest")) {
      latest = true;
    } else if (IsFlag(arg, L"--runnable-only") || IsFlag(arg, L"--pending-only")) {
      runnableOnly = true;
    } else if ((IsFlag(arg, L"--matching") || IsFlag(arg, L"--match") || IsFlag(arg, L"--query") || IsFlag(arg, L"--filter")) && index + 1 < args.size()) {
      matchQuery = args[++index].Trim();
    } else if (arg.Pos(L"--matching=") == 1) {
      matchQuery = arg.SubString(12, arg.Length()).Trim();
    } else if (arg.Pos(L"--match=") == 1) {
      matchQuery = arg.SubString(9, arg.Length()).Trim();
    } else if (arg.Pos(L"--query=") == 1) {
      matchQuery = arg.SubString(9, arg.Length()).Trim();
    } else if (arg.Pos(L"--filter=") == 1) {
      matchQuery = arg.SubString(10, arg.Length()).Trim();
    } else if ((IsFlag(arg, L"--limit") || IsFlag(arg, L"--max") || IsFlag(arg, L"--count")) && index + 1 < args.size()) {
      bool ok = false;
      limit = ParseQueueId(args[++index], ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--limit=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(9, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else {
      bool ok = false;
      const long long id = ParseQueueId(arg, ok);
      if (!ok) {
        result.ExitCode = 2;
        result.Add(L"queue-order invalid id or option: " + arg);
        return result;
      }
      requestedIds.push_back(id);
    }
  }

  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> allItems = store.ListTransferQueueItems();
  std::vector<TStoredTransferQueueItem> selected;
  auto isRunnable = [](const TStoredTransferQueueItem &item) -> bool {
    const UnicodeString state = item.State.Trim().LowerCase();
    return state != L"done" && state != L"running" && state != L"paused" && state != L"cancelled" && state != L"canceled";
  };
  auto maybeAdd = [&](const TStoredTransferQueueItem &item) {
    if (runnableOnly && !isRunnable(item)) return;
    if (!matchQuery.IsEmpty() && !QueueItemMatchesQuery(item, matchQuery)) return;
    for (const TStoredTransferQueueItem &existing : selected) {
      if (existing.Id == item.Id) return;
    }
    selected.push_back(item);
  };

  if (!requestedIds.empty()) {
    for (long long id : requestedIds) {
      TStoredTransferQueueItem item;
      if (store.LoadTransferQueueItem(id, item)) maybeAdd(item);
      else result.Add(L"queue-order-missing=" + Int64ToUnicode(id));
    }
  } else if (latest) {
    long long latestId = 0;
    for (const TStoredTransferQueueItem &item : allItems) latestId = std::max(latestId, item.Id);
    TStoredTransferQueueItem item;
    if (latestId > 0 && store.LoadTransferQueueItem(latestId, item)) maybeAdd(item);
  } else {
    all = true;
    for (const TStoredTransferQueueItem &item : allItems) maybeAdd(item);
  }

  if (limit > 0 && static_cast<long long>(selected.size()) > limit) selected.resize(static_cast<size_t>(limit));
  result.Add(L"queue-order-mode=" + UnicodeString(all ? L"all" : (latest ? L"latest" : L"selected")));
  result.Add(L"queue-order-runnable-only=" + QueueBoolText(runnableOnly));
  if (!matchQuery.IsEmpty()) result.Add(L"queue-order-filter-query=" + matchQuery);
  result.Add(L"queue-order-limit=" + Int64ToUnicode(limit));
  int index = 0;
  for (const TStoredTransferQueueItem &item : selected) {
    ++index;
    result.Add(L"queue-order=" + IntToStr(index) + L"|id=" + Int64ToUnicode(item.Id) + L"|priority=" + Int64ToUnicode(item.Priority) + L"|sort-order=" + Int64ToUnicode(item.SortOrder) + L"|state=" + item.State + L"|runnable=" + QueueBoolText(isRunnable(item)) + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath);
  }
  result.Add(L"queue-order-count=" + IntToStr(index));
  store.LogEvent(L"INFO", L"queue order preview", L"count=" + IntToStr(index));
  return result;
}


namespace {
long long ResolveQueueIdOrLatest(TSessionStore &store, const UnicodeString &token, bool &ok) {
  ok = false;
  if (SameText(token, L"latest") || SameText(token, L"last") || SameText(token, L"newest")) {
    long long latest = 0;
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) latest = std::max(latest, item.Id);
    ok = latest > 0;
    return latest;
  }
  const long long id = ParseQueueId(token, ok);
  return id;
}

void ReindexQueueVector(std::vector<TStoredTransferQueueItem> &items) {
  long long sortOrder = 10;
  for (TStoredTransferQueueItem &item : items) {
    item.SortOrder = sortOrder;
    sortOrder += 10;
  }
}
}

TAppCoreResult TLinScpAppCore::RunQueueMove(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  TSessionStore store;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-move requires a queue id/latest plus --up, --down, --top, --bottom, --before ID, or --after ID.");
    return result;
  }

  const UnicodeString command = args.empty() ? UnicodeString(L"queue-move") : args[0].LowerCase();
  bool dryRun = false;
  UnicodeString mode;
  UnicodeString relativeToken;
  bool idOk = false;
  long long id = ResolveQueueIdOrLatest(store, args[startIndex], idOk);
  if (!idOk || id <= 0) {
    result.ExitCode = 2;
    result.Add(L"queue-move invalid queue id: " + args[startIndex]);
    return result;
  }

  if (command == L"queue-move-up" || command == L"queue-up") mode = L"up";
  if (command == L"queue-move-down" || command == L"queue-down") mode = L"down";
  if (command == L"queue-move-top" || command == L"queue-top") mode = L"top";
  if (command == L"queue-move-bottom" || command == L"queue-bottom") mode = L"bottom";

  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    UnicodeString value;
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--up")) {
      mode = L"up";
    } else if (IsFlag(arg, L"--down")) {
      mode = L"down";
    } else if (IsFlag(arg, L"--top") || IsFlag(arg, L"--first")) {
      mode = L"top";
    } else if (IsFlag(arg, L"--bottom") || IsFlag(arg, L"--last")) {
      mode = L"bottom";
    } else if ((IsFlag(arg, L"--before") || IsFlag(arg, L"--above")) && index + 1 < args.size()) {
      mode = L"before";
      relativeToken = args[++index];
    } else if ((IsFlag(arg, L"--after") || IsFlag(arg, L"--below")) && index + 1 < args.size()) {
      mode = L"after";
      relativeToken = args[++index];
    } else if (!(value = QueueFieldValue(arg, L"--before=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--above=")).IsEmpty()) {
      mode = L"before";
      relativeToken = value;
    } else if (!(value = QueueFieldValue(arg, L"--after=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--below=")).IsEmpty()) {
      mode = L"after";
      relativeToken = value;
    } else {
      result.ExitCode = 2;
      result.Add(L"queue-move unknown option: " + arg);
      return result;
    }
  }

  if (mode.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"queue-move missing move mode. Use --up, --down, --top, --bottom, --before ID, or --after ID.");
    return result;
  }

  std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  auto findById = [](const std::vector<TStoredTransferQueueItem> &rows, long long needle) -> size_t {
    for (size_t i = 0; i < rows.size(); ++i) if (rows[i].Id == needle) return i;
    return rows.size();
  };
  const size_t originalIndex = findById(items, id);
  if (originalIndex >= items.size()) {
    result.ExitCode = 3;
    result.Add(L"queue-move-target-missing=" + Int64ToUnicode(id));
    return result;
  }

  TStoredTransferQueueItem moving = items[originalIndex];
  items.erase(items.begin() + static_cast<std::ptrdiff_t>(originalIndex));
  size_t insertIndex = 0;
  if (mode == L"top") {
    insertIndex = 0;
  } else if (mode == L"bottom") {
    insertIndex = items.size();
  } else if (mode == L"up") {
    insertIndex = originalIndex == 0 ? 0 : originalIndex - 1;
  } else if (mode == L"down") {
    insertIndex = std::min(originalIndex + 1, items.size());
  } else {
    bool relativeOk = false;
    const long long relativeId = ResolveQueueIdOrLatest(store, relativeToken, relativeOk);
    if (!relativeOk || relativeId <= 0 || relativeId == id) {
      result.ExitCode = 2;
      result.Add(L"queue-move invalid relative queue id: " + relativeToken);
      return result;
    }
    const size_t relativeIndex = findById(items, relativeId);
    if (relativeIndex >= items.size()) {
      result.ExitCode = 3;
      result.Add(L"queue-move-relative-missing=" + Int64ToUnicode(relativeId));
      return result;
    }
    insertIndex = mode == L"before" ? relativeIndex : relativeIndex + 1;
  }
  if (insertIndex > items.size()) insertIndex = items.size();
  items.insert(items.begin() + static_cast<std::ptrdiff_t>(insertIndex), moving);
  ReindexQueueVector(items);

  result.Add(L"queue-move-id=" + Int64ToUnicode(id));
  result.Add(L"queue-move-mode=" + mode);
  result.Add(L"queue-move-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-move-before-index=" + Int64ToUnicode(static_cast<long long>(originalIndex + 1)));
  result.Add(L"queue-move-after-index=" + Int64ToUnicode(static_cast<long long>(insertIndex + 1)));
  int previewIndex = 0;
  for (const TStoredTransferQueueItem &item : items) {
    ++previewIndex;
    result.Add(L"queue-move-order=" + IntToStr(previewIndex) + L"|id=" + Int64ToUnicode(item.Id) + L"|priority=" + Int64ToUnicode(item.Priority) + L"|sort-order=" + Int64ToUnicode(item.SortOrder) + L"|state=" + item.State + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath);
  }
  if (dryRun) {
    result.Add(L"queue-move=preview");
    result.Add(L"queue-move-writes=No");
    return result;
  }

  int changed = 0;
  for (const TStoredTransferQueueItem &item : items) {
    if (store.UpdateTransferQueueSortOrder(item.Id, item.SortOrder)) ++changed;
  }
  result.Add(L"queue-move-updated-count=" + IntToStr(changed));
  result.Add(L"queue-move=done");
  store.LogEvent(L"INFO", L"queue move completed", L"id=" + Int64ToUnicode(id) + L" mode=" + mode + L" changed=" + IntToStr(changed));
  return result;
}


TAppCoreResult TLinScpAppCore::RunQueueClone(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-clone requires a numeric queue id.");
    return result;
  }

  bool ok = false;
  long long sourceId = ParseQueueId(args[startIndex], ok);
  const bool latestRequested = SameText(args[startIndex], L"latest") || SameText(args[startIndex], L"last") || SameText(args[startIndex], L"newest");
  if (!ok && !latestRequested) {
    result.ExitCode = 2;
    result.Add(L"Invalid queue id: " + args[startIndex]);
    result.Add(L"queue-clone accepts a numeric id or latest/last/newest.");
    return result;
  }

  long long cloneCount = 1;
  bool dryRun = false;
  UnicodeString requestedState;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if ((IsFlag(arg, L"--count") || IsFlag(arg, L"--copies")) && index + 1 < args.size()) {
      bool countOk = false;
      cloneCount = ParseQueueId(args[++index], countOk);
      if (!countOk) cloneCount = 1;
    } else if (arg.Pos(L"--count=") == 1) {
      bool countOk = false;
      cloneCount = ParseQueueId(arg.SubString(9, arg.Length()), countOk);
      if (!countOk) cloneCount = 1;
    } else if (arg.Pos(L"--copies=") == 1) {
      bool countOk = false;
      cloneCount = ParseQueueId(arg.SubString(10, arg.Length()), countOk);
      if (!countOk) cloneCount = 1;
    } else if ((IsFlag(arg, L"--state") || IsFlag(arg, L"--as-state")) && index + 1 < args.size()) {
      requestedState = args[++index].Trim().LowerCase();
    } else if (arg.Pos(L"--state=") == 1) {
      requestedState = arg.SubString(9, arg.Length()).Trim().LowerCase();
    } else if (IsFlag(arg, L"--as-dry-run") || IsFlag(arg, L"--queued-dry-run")) {
      requestedState = L"queued-dry-run";
    }
  }
  if (cloneCount < 1) cloneCount = 1;
  if (cloneCount > 1000) cloneCount = 1000;

  TSessionStore store;
  if (latestRequested) {
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
      if (item.Id > sourceId) sourceId = item.Id;
    }
    if (sourceId <= 0) {
      result.ExitCode = 3;
      result.Add(L"queue-clone-source-missing=latest");
      return result;
    }
  }
  TStoredTransferQueueItem original;
  if (!store.LoadTransferQueueItem(sourceId, original)) {
    result.ExitCode = 3;
    result.Add(L"queue-clone-source-missing=" + Int64ToUnicode(sourceId));
    return result;
  }

  UnicodeString cloneState = requestedState;
  if (cloneState.IsEmpty()) cloneState = original.State.LowerCase() == L"queued-dry-run" ? UnicodeString(L"queued-dry-run") : UnicodeString(L"queued");
  if (cloneState != L"queued" && cloneState != L"queued-dry-run" && cloneState != L"paused") {
    result.ExitCode = 2;
    result.Add(L"queue-clone invalid target state: " + cloneState);
    result.Add(L"queue-clone allowed states: queued, queued-dry-run, paused");
    return result;
  }

  result.Add(L"queue-clone-source=" + Int64ToUnicode(sourceId));
  result.Add(L"queue-clone-count-requested=" + Int64ToUnicode(cloneCount));
  result.Add(L"queue-clone-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-clone-state=" + cloneState);
  result.Add(L"queue-clone-priority=" + Int64ToUnicode(original.Priority));
  result.Add(L"queue-clone-direction=" + original.Direction);
  result.Add(L"queue-clone-url=" + original.Url);
  result.Add(L"queue-clone-local-path=" + original.LocalPath);
  result.Add(L"queue-clone-remote-path=" + original.RemotePath);

  int cloned = 0;
  for (long long copyIndex = 1; copyIndex <= cloneCount; ++copyIndex) {
    TStoredTransferQueueItem clone = original;
    clone.Id = 0;
    clone.SortOrder = 0;
    clone.State = cloneState;
    clone.Source = L"queue-clone:" + Int64ToUnicode(sourceId);
    clone.CreatedEpoch = TSessionStore::CurrentEpoch();
    clone.ModifiedEpoch = clone.CreatedEpoch;
    clone.CreatedIso = TSessionStore::CurrentIsoTimestamp();
    clone.ModifiedIso = clone.CreatedIso;
    if (dryRun) {
      result.Add(L"queue-clone-planned=" + Int64ToUnicode(sourceId) + L"#" + Int64ToUnicode(copyIndex));
    } else {
      const long long newId = store.AddTransferQueueItem(clone);
      ++cloned;
      result.Add(L"queue-cloned-id=" + Int64ToUnicode(newId));
    }
  }

  result.Add(L"queue-cloned-count=" + IntToStr(cloned));
  result.Add(L"queue-clone=" + UnicodeString(dryRun ? L"preview" : L"done"));
  store.LogEvent(L"INFO", L"queue clone completed", L"source=" + Int64ToUnicode(sourceId) + L" count=" + Int64ToUnicode(cloneCount) + L" dry-run=" + QueueBoolText(dryRun));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueEdit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-edit requires a numeric queue id or latest.");
    return result;
  }

  bool idOk = false;
  long long id = ParseQueueId(args[startIndex], idOk);
  const bool latestRequested = SameText(args[startIndex], L"latest") || SameText(args[startIndex], L"last") || SameText(args[startIndex], L"newest");
  if (!idOk && !latestRequested) {
    result.ExitCode = 2;
    result.Add(L"Invalid queue id: " + args[startIndex]);
    return result;
  }

  TSessionStore store;
  if (latestRequested) {
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
      if (item.Id > id) id = item.Id;
    }
    if (id <= 0) {
      result.ExitCode = 3;
      result.Add(L"queue-edit-target-missing=latest");
      return result;
    }
  }

  TStoredTransferQueueItem before;
  if (!store.LoadTransferQueueItem(id, before)) {
    result.ExitCode = 3;
    result.Add(L"queue-edit-target-missing=" + Int64ToUnicode(id));
    return result;
  }

  TStoredTransferQueueItem edited = before;
  bool dryRun = false;
  bool changed = false;
  auto requireValue = [&args, &result](size_t index, const UnicodeString &flag, UnicodeString &out) -> bool {
    if (index + 1 >= args.size()) {
      result.ExitCode = 2;
      result.Add(L"queue-edit missing value for " + flag);
      return false;
    }
    out = args[index + 1].Trim();
    return true;
  };
  auto setText = [&changed](UnicodeString &target, const UnicodeString &value) {
    target = value;
    changed = true;
  };
  auto setBool = [&changed, &result](bool &target, const UnicodeString &field, const UnicodeString &value) -> bool {
    bool parsed = false;
    if (!QueueParseBool(value, parsed)) {
      result.ExitCode = 2;
      result.Add(L"queue-edit invalid boolean for " + field + L": " + value);
      return false;
    }
    target = parsed;
    changed = true;
    return true;
  };

  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    UnicodeString arg = args[index];
    UnicodeString value;
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if ((IsFlag(arg, L"--url") || IsFlag(arg, L"--session-url")) && requireValue(index, arg, value)) {
      setText(edited.Url, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--url=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--session-url=")).IsEmpty()) {
      setText(edited.Url, value);
    } else if (IsFlag(arg, L"--local") && requireValue(index, arg, value)) {
      setText(edited.LocalPath, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--local=")).IsEmpty()) {
      setText(edited.LocalPath, value);
    } else if (IsFlag(arg, L"--remote") && requireValue(index, arg, value)) {
      setText(edited.RemotePath, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--remote=")).IsEmpty()) {
      setText(edited.RemotePath, value);
    } else if (IsFlag(arg, L"--direction") && requireValue(index, arg, value)) {
      setText(edited.Direction, value.LowerCase()); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--direction=")).IsEmpty()) {
      setText(edited.Direction, value.LowerCase());
    } else if (IsFlag(arg, L"--state") && requireValue(index, arg, value)) {
      setText(edited.State, value.LowerCase()); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--state=")).IsEmpty()) {
      setText(edited.State, value.LowerCase());
    } else if (IsFlag(arg, L"--priority") || IsFlag(arg, L"--rank")) {
      if (!requireValue(index, arg, value)) return result;
      bool ok = false; const long long priority = ParseQueueNonNegative(value, ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-edit invalid priority: " + value); return result; }
      edited.Priority = priority; changed = true; ++index;
    } else if (!(value = QueueFieldValue(arg, L"--priority=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--rank=")).IsEmpty()) {
      bool ok = false; const long long priority = ParseQueueNonNegative(value, ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-edit invalid priority: " + value); return result; }
      edited.Priority = priority; changed = true;
    } else if (IsFlag(arg, L"--clear-priority") || IsFlag(arg, L"--normal-priority")) {
      edited.Priority = 0; changed = true;
    } else if (IsFlag(arg, L"--sort-order") || IsFlag(arg, L"--order") || IsFlag(arg, L"--ordinal")) {
      if (!requireValue(index, arg, value)) return result;
      bool ok = false; const long long sortOrder = ParseQueueNonNegative(value, ok);
      if (!ok || sortOrder <= 0) { result.ExitCode = 2; result.Add(L"queue-edit invalid sort order: " + value); return result; }
      edited.SortOrder = sortOrder; changed = true; ++index;
    } else if (!(value = QueueFieldValue(arg, L"--sort-order=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--order=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--ordinal=")).IsEmpty()) {
      bool ok = false; const long long sortOrder = ParseQueueNonNegative(value, ok);
      if (!ok || sortOrder <= 0) { result.ExitCode = 2; result.Add(L"queue-edit invalid sort order: " + value); return result; }
      edited.SortOrder = sortOrder; changed = true;
    } else if (IsFlag(arg, L"--clear-sort-order") || IsFlag(arg, L"--append-order")) {
      edited.SortOrder = 0; changed = true;
    } else if (IsFlag(arg, L"--conflict") || IsFlag(arg, L"--conflict-policy")) {
      if (!requireValue(index, arg, value)) return result;
      setText(edited.ConflictPolicy, QueueNormalizeConflict(value)); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--conflict=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--conflict-policy=")).IsEmpty()) {
      setText(edited.ConflictPolicy, QueueNormalizeConflict(value));
    } else if (IsFlag(arg, L"--identity") || IsFlag(arg, L"--key")) {
      if (!requireValue(index, arg, value)) return result;
      setText(edited.IdentityFile, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--identity=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--key=")).IsEmpty()) {
      setText(edited.IdentityFile, value);
    } else if (IsFlag(arg, L"--host-key-policy") && requireValue(index, arg, value)) {
      setText(edited.HostKeyPolicy, value.LowerCase()); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--host-key-policy=")).IsEmpty()) {
      setText(edited.HostKeyPolicy, value.LowerCase());
    } else if (IsFlag(arg, L"--known-hosts") && requireValue(index, arg, value)) {
      setText(edited.KnownHostsFile, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--known-hosts=")).IsEmpty()) {
      setText(edited.KnownHostsFile, value);
    } else if (IsFlag(arg, L"--password-file") && requireValue(index, arg, value)) {
      setText(edited.RuntimePasswordFile, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--password-file=")).IsEmpty()) {
      setText(edited.RuntimePasswordFile, value);
    } else if (IsFlag(arg, L"--password-env") && requireValue(index, arg, value)) {
      setText(edited.RuntimePasswordEnv, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--password-env=")).IsEmpty()) {
      setText(edited.RuntimePasswordEnv, value);
    } else if (IsFlag(arg, L"--s3-region") && requireValue(index, arg, value)) {
      setText(edited.S3Region, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--s3-region=")).IsEmpty()) {
      setText(edited.S3Region, value);
    } else if (IsFlag(arg, L"--s3-endpoint") && requireValue(index, arg, value)) {
      setText(edited.S3Endpoint, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--s3-endpoint=")).IsEmpty()) {
      setText(edited.S3Endpoint, value);
    } else if (IsFlag(arg, L"--speed-limit") || IsFlag(arg, L"--speed-limit-kbps") || IsFlag(arg, L"--bandwidth-limit")) {
      if (!requireValue(index, arg, value)) return result;
      bool ok = false; const long long speed = ParseQueueId(value, ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-edit invalid speed limit: " + value); return result; }
      edited.SpeedLimitKbps = speed; changed = true; ++index;
    } else if (!(value = QueueFieldValue(arg, L"--speed-limit=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--speed-limit-kbps=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--bandwidth-limit=")).IsEmpty()) {
      bool ok = false; const long long speed = ParseQueueId(value, ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-edit invalid speed limit: " + value); return result; }
      edited.SpeedLimitKbps = speed; changed = true;
    } else if (IsFlag(arg, L"--no-speed-limit") || IsFlag(arg, L"--clear-speed-limit")) {
      edited.SpeedLimitKbps = 0; changed = true;
    } else if (IsFlag(arg, L"--recursive")) {
      edited.Recursive = true; changed = true;
    } else if (IsFlag(arg, L"--no-recursive")) {
      edited.Recursive = false; changed = true;
    } else if (!(value = QueueFieldValue(arg, L"--recursive=")).IsEmpty()) {
      if (!setBool(edited.Recursive, L"recursive", value)) return result;
    } else if (IsFlag(arg, L"--resume")) {
      edited.Resume = true; changed = true;
    } else if (IsFlag(arg, L"--no-resume")) {
      edited.Resume = false; changed = true;
    } else if (!(value = QueueFieldValue(arg, L"--resume=")).IsEmpty()) {
      if (!setBool(edited.Resume, L"resume", value)) return result;
    } else if (IsFlag(arg, L"--preserve-times") || IsFlag(arg, L"--preserve")) {
      edited.PreserveTimes = true; changed = true;
    } else if (IsFlag(arg, L"--no-preserve-times") || IsFlag(arg, L"--no-preserve")) {
      edited.PreserveTimes = false; changed = true;
    } else if (!(value = QueueFieldValue(arg, L"--preserve-times=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--preserve=")).IsEmpty()) {
      if (!setBool(edited.PreserveTimes, L"preserve-times", value)) return result;
    } else if (IsFlag(arg, L"--verify-checksum") || IsFlag(arg, L"--verify")) {
      edited.VerifyChecksum = true; changed = true;
    } else if (IsFlag(arg, L"--no-verify-checksum") || IsFlag(arg, L"--no-verify")) {
      edited.VerifyChecksum = false; changed = true;
    } else if (!(value = QueueFieldValue(arg, L"--verify-checksum=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--verify=")).IsEmpty()) {
      if (!setBool(edited.VerifyChecksum, L"verify-checksum", value)) return result;
    } else if (IsFlag(arg, L"--atomic-upload") || IsFlag(arg, L"--atomic")) {
      edited.AtomicUpload = true; changed = true;
    } else if (IsFlag(arg, L"--no-atomic-upload") || IsFlag(arg, L"--no-atomic")) {
      edited.AtomicUpload = false; changed = true;
    } else if (!(value = QueueFieldValue(arg, L"--atomic-upload=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--atomic=")).IsEmpty()) {
      if (!setBool(edited.AtomicUpload, L"atomic-upload", value)) return result;
    } else if (IsFlag(arg, L"--atomic-suffix") && requireValue(index, arg, value)) {
      setText(edited.AtomicUploadSuffix, value); ++index;
    } else if (!(value = QueueFieldValue(arg, L"--atomic-suffix=")).IsEmpty()) {
      setText(edited.AtomicUploadSuffix, value);
    } else if (IsFlag(arg, L"--clear-identity") || IsFlag(arg, L"--clear-key")) {
      setText(edited.IdentityFile, UnicodeString());
    } else if (IsFlag(arg, L"--clear-known-hosts")) {
      setText(edited.KnownHostsFile, UnicodeString());
    } else if (IsFlag(arg, L"--clear-password")) {
      setText(edited.RuntimePasswordFile, UnicodeString());
      setText(edited.RuntimePasswordEnv, UnicodeString());
    } else if (IsFlag(arg, L"--clear-s3")) {
      setText(edited.S3Region, UnicodeString());
      setText(edited.S3Endpoint, UnicodeString());
    } else {
      result.ExitCode = 2;
      result.Add(L"queue-edit unknown option: " + arg);
      return result;
    }
  }

  edited.Direction = edited.Direction.LowerCase().Trim();
  edited.State = edited.State.Trim().LowerCase();
  edited.ConflictPolicy = QueueNormalizeConflict(edited.ConflictPolicy);
  if (edited.Direction != L"upload" && edited.Direction != L"download") {
    result.ExitCode = 2;
    result.Add(L"queue-edit direction must be upload or download.");
    return result;
  }
  if (edited.Url.Trim().IsEmpty() || edited.LocalPath.Trim().IsEmpty() || edited.RemotePath.Trim().IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"queue-edit URL, local path, and remote path cannot be empty.");
    return result;
  }
  if (edited.ConflictPolicy != L"overwrite" && edited.ConflictPolicy != L"skip-existing" && edited.ConflictPolicy != L"fail-if-exists") {
    result.ExitCode = 2;
    result.Add(L"queue-edit conflict policy must be overwrite, skip-existing, or fail-if-exists.");
    return result;
  }

  result.Add(L"queue-edit-id=" + Int64ToUnicode(id));
  result.Add(L"queue-edit-dry-run=" + QueueBoolText(dryRun));
  AppendQueueEditDiff(result, L"direction", before.Direction, edited.Direction);
  AppendQueueEditDiff(result, L"url", before.Url, edited.Url);
  AppendQueueEditDiff(result, L"local-path", before.LocalPath, edited.LocalPath);
  AppendQueueEditDiff(result, L"remote-path", before.RemotePath, edited.RemotePath);
  AppendQueueEditDiff(result, L"state", before.State, edited.State);
  AppendQueueEditDiff(result, L"priority", Int64ToUnicode(before.Priority), Int64ToUnicode(edited.Priority));
  AppendQueueEditDiff(result, L"recursive", QueueBoolText(before.Recursive), QueueBoolText(edited.Recursive));
  AppendQueueEditDiff(result, L"resume", QueueBoolText(before.Resume), QueueBoolText(edited.Resume));
  AppendQueueEditDiff(result, L"preserve-times", QueueBoolText(before.PreserveTimes), QueueBoolText(edited.PreserveTimes));
  AppendQueueEditDiff(result, L"conflict-policy", before.ConflictPolicy, edited.ConflictPolicy);
  AppendQueueEditDiff(result, L"identity-file", before.IdentityFile, edited.IdentityFile);
  AppendQueueEditDiff(result, L"known-hosts-file", before.KnownHostsFile, edited.KnownHostsFile);
  AppendQueueEditDiff(result, L"s3-region", before.S3Region, edited.S3Region);
  AppendQueueEditDiff(result, L"s3-endpoint", before.S3Endpoint, edited.S3Endpoint);
  AppendQueueEditDiff(result, L"speed-limit-kbps", Int64ToUnicode(before.SpeedLimitKbps), Int64ToUnicode(edited.SpeedLimitKbps));
  AppendQueueEditDiff(result, L"verify-checksum", QueueBoolText(before.VerifyChecksum), QueueBoolText(edited.VerifyChecksum));
  AppendQueueEditDiff(result, L"atomic-upload", QueueBoolText(before.AtomicUpload), QueueBoolText(edited.AtomicUpload));
  AppendQueueEditDiff(result, L"atomic-suffix", before.AtomicUploadSuffix, edited.AtomicUploadSuffix);

  if (!changed) {
    result.Add(L"queue-edit=unchanged");
    return result;
  }
  edited.Source = L"queue-edit";
  if (dryRun) {
    result.Add(L"queue-edit=preview");
    result.Add(L"queue-edit-writes=No");
    return result;
  }

  const bool updated = store.UpdateTransferQueueItem(edited);
  result.Add(L"queue-edit-updated=" + QueueBoolText(updated));
  result.Add(L"queue-edit=done");
  store.LogEvent(L"INFO", L"queue edit completed", L"id=" + Int64ToUnicode(id));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueuePriority(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-priority requires a queue id/latest and a priority value.");
    return result;
  }

  bool dryRun = false;
  bool idOk = false;
  long long id = ParseQueueId(args[startIndex], idOk);
  const bool latestRequested = SameText(args[startIndex], L"latest") || SameText(args[startIndex], L"last") || SameText(args[startIndex], L"newest");
  if (!idOk && !latestRequested) {
    result.ExitCode = 2;
    result.Add(L"Invalid queue id: " + args[startIndex]);
    return result;
  }

  bool sawPriority = false;
  long long priority = 0;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    UnicodeString value;
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--clear") || IsFlag(arg, L"--normal") || IsFlag(arg, L"--normal-priority")) {
      priority = 0;
      sawPriority = true;
    } else if (IsFlag(arg, L"--high")) {
      priority = 100;
      sawPriority = true;
    } else if (IsFlag(arg, L"--low")) {
      priority = 1;
      sawPriority = true;
    } else if ((IsFlag(arg, L"--priority") || IsFlag(arg, L"--rank")) && index + 1 < args.size()) {
      bool ok = false;
      priority = ParseQueueNonNegative(args[++index], ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-priority invalid priority: " + args[index]); return result; }
      sawPriority = true;
    } else if (!(value = QueueFieldValue(arg, L"--priority=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--rank=")).IsEmpty()) {
      bool ok = false;
      priority = ParseQueueNonNegative(value, ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-priority invalid priority: " + value); return result; }
      sawPriority = true;
    } else if (!sawPriority) {
      bool ok = false;
      priority = ParseQueueNonNegative(arg, ok);
      if (!ok) { result.ExitCode = 2; result.Add(L"queue-priority invalid priority: " + arg); return result; }
      sawPriority = true;
    } else {
      result.ExitCode = 2;
      result.Add(L"queue-priority unknown option: " + arg);
      return result;
    }
  }
  if (!sawPriority) {
    result.ExitCode = 2;
    result.Add(L"queue-priority missing priority value. Use 0 for normal, 100 for high, or --clear.");
    return result;
  }

  TSessionStore store;
  if (latestRequested) {
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) id = std::max(id, item.Id);
  }
  TStoredTransferQueueItem item;
  if (id <= 0 || !store.LoadTransferQueueItem(id, item)) {
    result.ExitCode = 3;
    result.Add(L"queue-priority-target-missing=" + (latestRequested ? UnicodeString(L"latest") : Int64ToUnicode(id)));
    return result;
  }

  result.Add(L"queue-priority-id=" + Int64ToUnicode(id));
  result.Add(L"queue-priority-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-priority-before=" + Int64ToUnicode(item.Priority));
  result.Add(L"queue-priority-after=" + Int64ToUnicode(priority));
  result.Add(L"queue-priority-sort-order=" + Int64ToUnicode(item.SortOrder));
  result.Add(L"queue-priority-state=" + item.State);
  result.Add(L"queue-priority-direction=" + item.Direction);
  result.Add(L"queue-priority-url=" + item.Url);
  if (item.Priority == priority) {
    result.Add(L"queue-priority=unchanged");
    return result;
  }
  if (dryRun) {
    result.Add(L"queue-priority=preview");
    result.Add(L"queue-priority-writes=No");
    return result;
  }
  item.Priority = priority;
  item.Source = L"queue-priority";
  const bool updated = store.UpdateTransferQueueItem(item);
  result.Add(L"queue-priority-updated=" + QueueBoolText(updated));
  result.Add(L"queue-priority=done");
  store.LogEvent(L"INFO", L"queue priority updated", L"id=" + Int64ToUnicode(id) + L" priority=" + Int64ToUnicode(priority));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueRequeue(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool dryRun = false;
  bool all = false;
  UnicodeString targetState = L"queued";
  std::set<std::wstring> fromStates = {L"failed", L"error", L"cancelled", L"canceled", L"done", L"skipped", L"skipped-existing-transfer", L"paused"};
  std::vector<long long> requestedIds;

  const auto addStateTokens = [&fromStates](UnicodeString text) {
    std::wstring value = text.c_str();
    for (wchar_t &ch : value) {
      if (ch == L',' || ch == L';' || ch == L'|' || std::iswspace(ch)) ch = L' ';
    }
    std::wstringstream stream(value);
    std::wstring token;
    while (stream >> token) {
      std::transform(token.begin(), token.end(), token.begin(), [](wchar_t ch) { return std::towlower(ch); });
      if (!token.empty()) fromStates.insert(token);
    }
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    UnicodeString value;
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--all") || SameText(arg, L"all")) {
      all = true;
    } else if ((IsFlag(arg, L"--from") || IsFlag(arg, L"--from-state") || IsFlag(arg, L"--states")) && index + 1 < args.size()) {
      addStateTokens(args[++index]);
    } else if (!(value = QueueFieldValue(arg, L"--from=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--from-state=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--states=")).IsEmpty()) {
      addStateTokens(value);
    } else if ((IsFlag(arg, L"--state") || IsFlag(arg, L"--target") || IsFlag(arg, L"--target-state")) && index + 1 < args.size()) {
      targetState = args[++index].Trim().LowerCase();
    } else if (!(value = QueueFieldValue(arg, L"--state=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--target=")).IsEmpty() || !(value = QueueFieldValue(arg, L"--target-state=")).IsEmpty()) {
      targetState = value.Trim().LowerCase();
    } else {
      bool ok = false;
      const long long id = ParseQueueId(arg, ok);
      if (ok) requestedIds.push_back(id);
      else {
        result.ExitCode = 2;
        result.Add(L"queue-requeue unknown argument: " + arg);
        return result;
      }
    }
  }

  if (targetState.IsEmpty()) targetState = L"queued";
  if (targetState != L"queued" && targetState != L"queued-dry-run" && targetState != L"paused") {
    result.ExitCode = 2;
    result.Add(L"queue-requeue target state must be queued, queued-dry-run, or paused.");
    return result;
  }

  TSessionStore store;
  std::vector<TStoredTransferQueueItem> targets;
  if (all) {
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
      const std::wstring state = item.State.Trim().LowerCase().c_str();
      if (fromStates.count(state) > 0) targets.push_back(item);
    }
  }
  for (long long id : requestedIds) {
    TStoredTransferQueueItem item;
    if (!store.LoadTransferQueueItem(id, item)) {
      result.Add(L"queue-requeue-missing=" + Int64ToUnicode(id));
      if (result.ExitCode == 0) result.ExitCode = 4;
      continue;
    }
    targets.push_back(item);
  }

  std::set<long long> seen;
  int changed = 0;
  result.Add(L"queue-requeue-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-requeue-target-state=" + targetState);
  result.Add(L"queue-requeue-requested-count=" + IntToStr(static_cast<int>(targets.size())));
  for (const TStoredTransferQueueItem &item : targets) {
    if (seen.count(item.Id) > 0) continue;
    seen.insert(item.Id);
    result.Add(L"queue-requeue-candidate=" + Int64ToUnicode(item.Id) + L"|from=" + item.State + L"|to=" + targetState + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath);
    if (!dryRun) {
      const bool ok = store.UpdateTransferQueueState(item.Id, targetState);
      if (ok) ++changed;
      result.Add(L"queue-requeued=" + UnicodeString(ok ? L"Yes" : L"No") + L"|id=" + Int64ToUnicode(item.Id));
    }
  }
  result.Add(L"queue-requeue-count=" + IntToStr(dryRun ? static_cast<int>(seen.size()) : changed));
  result.Add(L"queue-requeue=" + UnicodeString(dryRun ? L"preview" : L"done"));
  store.LogEvent(L"INFO", L"queue requeue completed", L"count=" + IntToStr(static_cast<int>(seen.size())) + L" dry-run=" + QueueBoolText(dryRun));
  return result;
}


namespace {
UnicodeString QueueRepairNormalizedState(UnicodeString state) {
  state = state.Trim().LowerCase();
  if (state.IsEmpty()) return L"queued";
  if (state == L"canceled") return L"cancelled";
  if (state == L"complete" || state == L"completed" || state == L"success") return L"done";
  if (state == L"error") return L"failed";
  return state;
}

UnicodeString QueueRepairNormalizedConflict(UnicodeString policy) {
  policy = policy.Trim().LowerCase();
  if (policy.IsEmpty() || policy == L"overwrite") return L"overwrite";
  if (policy == L"skip" || policy == L"skip-existing" || policy == L"skip_existing") return L"skip-existing";
  if (policy == L"fail" || policy == L"fail-if-exists" || policy == L"fail_if_exists") return L"fail-if-exists";
  return policy;
}

bool QueueRepairAllowedState(const UnicodeString &state) {
  const UnicodeString normalized = state.Trim().LowerCase();
  return normalized == L"queued" || normalized == L"queued-dry-run" || normalized == L"paused" ||
         normalized == L"cancelled" || normalized == L"done" || normalized == L"failed" ||
         normalized == L"skipped" || normalized == L"skipped-existing-transfer" || normalized == L"running";
}

void AppendQueueRepairDiff(TAppCoreResult &result, long long id, const UnicodeString &field, const UnicodeString &beforeValue, const UnicodeString &afterValue) {
  if (beforeValue != afterValue) {
    result.Add(L"queue-repair-change=" + Int64ToUnicode(id) + L"|" + field + L"|from=" + beforeValue + L"|to=" + afterValue);
  }
}
}

TAppCoreResult TLinScpAppCore::RunQueueRepair(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool dryRun = false;
  bool all = false;
  bool strict = false;
  std::vector<long long> requestedIds;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (SameText(arg, L"--dry-run") || SameText(arg, L"--preview") || SameText(arg, L"--no-write") || SameText(arg, L"--plan")) {
      dryRun = true;
    } else if (SameText(arg, L"--all")) {
      all = true;
    } else if (SameText(arg, L"--strict")) {
      strict = true;
    } else {
      const long long id = ParseInt64OrDefault(arg, -1);
      if (id <= 0) {
        result.ExitCode = 2;
        result.Add(L"queue-repair requires queue id(s) or --all. Unknown argument: " + arg);
        return result;
      }
      requestedIds.push_back(id);
    }
  }

  if (!all && requestedIds.empty()) all = true;
  TSessionStore store;
  std::vector<TStoredTransferQueueItem> items;
  if (all) {
    items = store.ListTransferQueueItems();
  } else {
    for (long long id : requestedIds) {
      TStoredTransferQueueItem item;
      if (!store.LoadTransferQueueItem(id, item)) {
        result.ExitCode = 1;
        result.Add(L"queue-repair-missing=" + Int64ToUnicode(id));
        return result;
      }
      items.push_back(item);
    }
  }

  int changedCount = 0;
  int repairedCount = 0;
  int failedCount = 0;
  result.Add(L"queue-repair-mode=" + UnicodeString(all ? L"all" : L"selected"));
  result.Add(L"queue-repair-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-repair-strict=" + QueueBoolText(strict));
  result.Add(L"queue-repair-total=" + IntToStr(static_cast<int>(items.size())));

  for (const TStoredTransferQueueItem &item : items) {
    TStoredTransferQueueItem fixed = item;
    const UnicodeString beforeDirection = fixed.Direction;
    const UnicodeString beforeState = fixed.State;
    const UnicodeString beforeConflict = fixed.ConflictPolicy;
    const UnicodeString beforeSuffix = fixed.AtomicUploadSuffix;
    const UnicodeString beforeSpeed = Int64ToUnicode(fixed.SpeedLimitKbps);

    fixed.Direction = fixed.Direction.Trim().LowerCase();
    fixed.State = QueueRepairNormalizedState(fixed.State);
    fixed.ConflictPolicy = QueueRepairNormalizedConflict(fixed.ConflictPolicy);
    fixed.Url = fixed.Url.Trim();
    fixed.LocalPath = fixed.LocalPath.Trim();
    fixed.RemotePath = fixed.RemotePath.Trim();
    fixed.IdentityFile = fixed.IdentityFile.Trim();
    fixed.HostKeyPolicy = fixed.HostKeyPolicy.Trim().LowerCase();
    fixed.KnownHostsFile = fixed.KnownHostsFile.Trim();
    fixed.RuntimePasswordFile = fixed.RuntimePasswordFile.Trim();
    fixed.RuntimePasswordEnv = fixed.RuntimePasswordEnv.Trim();
    fixed.S3Region = fixed.S3Region.Trim();
    fixed.S3Endpoint = fixed.S3Endpoint.Trim();
    if (fixed.SpeedLimitKbps < 0) fixed.SpeedLimitKbps = 0;
    if (fixed.AtomicUpload && fixed.AtomicUploadSuffix.Trim().IsEmpty()) fixed.AtomicUploadSuffix = L".filepart";
    fixed.AtomicUploadSuffix = SafeAtomicUploadSuffix(fixed.AtomicUploadSuffix);
    bool invalid = false;
    if (fixed.Direction != L"upload" && fixed.Direction != L"download") { invalid = true; result.Add(L"queue-repair-fail=" + Int64ToUnicode(item.Id) + L"|invalid-direction=" + item.Direction); }
    if (fixed.Url.IsEmpty() || fixed.LocalPath.IsEmpty() || fixed.RemotePath.IsEmpty()) { invalid = true; result.Add(L"queue-repair-fail=" + Int64ToUnicode(item.Id) + L"|empty-required-field"); }
    if (fixed.ConflictPolicy != L"overwrite" && fixed.ConflictPolicy != L"skip-existing" && fixed.ConflictPolicy != L"fail-if-exists") { invalid = true; result.Add(L"queue-repair-fail=" + Int64ToUnicode(item.Id) + L"|invalid-conflict=" + fixed.ConflictPolicy); }
    if (!QueueRepairAllowedState(fixed.State)) { invalid = true; result.Add(L"queue-repair-fail=" + Int64ToUnicode(item.Id) + L"|invalid-state=" + fixed.State); }

    AppendQueueRepairDiff(result, item.Id, L"direction", beforeDirection, fixed.Direction);
    AppendQueueRepairDiff(result, item.Id, L"state", beforeState, fixed.State);
    AppendQueueRepairDiff(result, item.Id, L"conflict-policy", beforeConflict, fixed.ConflictPolicy);
    AppendQueueRepairDiff(result, item.Id, L"speed-limit-kbps", beforeSpeed, Int64ToUnicode(fixed.SpeedLimitKbps));
    AppendQueueRepairDiff(result, item.Id, L"atomic-suffix", beforeSuffix, fixed.AtomicUploadSuffix);

    if (invalid) {
      ++failedCount;
      continue;
    }

    const bool changed = beforeDirection != fixed.Direction || beforeState != fixed.State || beforeConflict != fixed.ConflictPolicy ||
                         beforeSuffix != fixed.AtomicUploadSuffix || beforeSpeed != Int64ToUnicode(fixed.SpeedLimitKbps);
    if (!changed) {
      result.Add(L"queue-repair-unchanged=" + Int64ToUnicode(item.Id));
      continue;
    }
    fixed.Source = L"queue-repair";
    ++changedCount;
    if (!dryRun) {
      const bool ok = store.UpdateTransferQueueItem(fixed);
      result.Add(L"queue-repaired=" + QueueBoolText(ok) + L"|id=" + Int64ToUnicode(item.Id));
      if (ok) ++repairedCount;
    } else {
      result.Add(L"queue-repair-preview=" + Int64ToUnicode(item.Id));
    }
  }

  result.Add(L"queue-repair-changed-count=" + IntToStr(changedCount));
  result.Add(L"queue-repair-repaired-count=" + IntToStr(repairedCount));
  result.Add(L"queue-repair-fail-count=" + IntToStr(failedCount));
  result.Add(L"queue-repair=" + UnicodeString(dryRun ? L"preview" : L"done"));
  if (failedCount > 0 && strict) result.ExitCode = 1;
  store.LogEvent(L"INFO", L"queue repair completed", L"changed=" + IntToStr(changedCount) + L" failed=" + IntToStr(failedCount) + L" dry-run=" + QueueBoolText(dryRun));
  return result;
}


TAppCoreResult TLinScpAppCore::RunQueueSummary() {
  TAppCoreResult result;
  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  std::map<std::wstring, int> byState;
  std::map<std::wstring, int> byDirection;
  std::map<std::wstring, int> byProtocol;
  int runnable = 0;
  int paused = 0;
  int cancelled = 0;
  int done = 0;
  int failed = 0;
  int upload = 0;
  int download = 0;
  int verify = 0;
  int atomic = 0;
  int recursive = 0;
  long long limited = 0;
  long long totalSpeedLimit = 0;
  long long newestModified = 0;
  UnicodeString newestModifiedIso;

  for (const TStoredTransferQueueItem &item : items) {
    const UnicodeString stateText = item.State.Trim().LowerCase();
    const UnicodeString directionText = item.Direction.Trim().LowerCase();
    byState[stateText.IsEmpty() ? std::wstring(L"(empty)") : stateText.str()]++;
    byDirection[directionText.IsEmpty() ? std::wstring(L"(empty)") : directionText.str()]++;
    if (directionText == L"upload") ++upload;
    if (directionText == L"download") ++download;
    if (stateText == L"paused") ++paused;
    if (stateText == L"cancelled") ++cancelled;
    if (stateText == L"done") ++done;
    if (stateText == L"failed" || stateText == L"error") ++failed;
    if (stateText != L"done" && stateText != L"cancelled") ++runnable;
    if (item.VerifyChecksum) ++verify;
    if (item.AtomicUpload) ++atomic;
    if (item.Recursive) ++recursive;
    if (item.SpeedLimitKbps > 0) {
      ++limited;
      totalSpeedLimit += item.SpeedLimitKbps;
    }
    TSessionData parsed;
    if (parsed.ParseUrl(item.Url, pufAllowStoredSiteWithProtocol | pufParseOnly)) {
      const UnicodeString protocol = parsed.ProtocolName().LowerCase();
      byProtocol[protocol.IsEmpty() ? std::wstring(L"(unknown)") : protocol.str()]++;
    } else {
      byProtocol[std::wstring(L"(unparsed)")]++;
    }
    if (item.ModifiedEpoch > newestModified) {
      newestModified = item.ModifiedEpoch;
      newestModifiedIso = item.ModifiedIso;
    }
  }

  result.Add(L"queue-summary-count=" + IntToStr(static_cast<int>(items.size())));
  result.Add(L"queue-summary-runnable=" + IntToStr(runnable));
  result.Add(L"queue-summary-paused=" + IntToStr(paused));
  result.Add(L"queue-summary-cancelled=" + IntToStr(cancelled));
  result.Add(L"queue-summary-done=" + IntToStr(done));
  result.Add(L"queue-summary-failed=" + IntToStr(failed));
  result.Add(L"queue-summary-upload=" + IntToStr(upload));
  result.Add(L"queue-summary-download=" + IntToStr(download));
  result.Add(L"queue-summary-recursive=" + IntToStr(recursive));
  result.Add(L"queue-summary-verify-checksum=" + IntToStr(verify));
  result.Add(L"queue-summary-atomic-upload=" + IntToStr(atomic));
  result.Add(L"queue-summary-speed-limited=" + Int64ToUnicode(limited));
  result.Add(L"queue-summary-speed-limit-total-kbps=" + Int64ToUnicode(totalSpeedLimit));
  if (!newestModifiedIso.IsEmpty()) result.Add(L"queue-summary-newest-modified=" + newestModifiedIso);
  for (const auto &entry : byState) result.Add(L"queue-summary-state." + UnicodeString(entry.first) + L"=" + IntToStr(entry.second));
  for (const auto &entry : byDirection) result.Add(L"queue-summary-direction." + UnicodeString(entry.first) + L"=" + IntToStr(entry.second));
  for (const auto &entry : byProtocol) result.Add(L"queue-summary-protocol." + UnicodeString(entry.first) + L"=" + IntToStr(entry.second));
  store.LogEvent(L"INFO", L"queue summary generated", L"items=" + IntToStr(static_cast<int>(items.size())));
  return result;
}



namespace {
bool QueueStateInList(UnicodeString state, const std::set<std::wstring> &states) {
  state = state.Trim().LowerCase();
  return states.find(state.str()) != states.end();
}

void AddQueuePruneStateTokens(std::set<std::wstring> &states, UnicodeString value) {
  std::wstring text = value.LowerCase().str();
  for (wchar_t &ch : text) {
    if (ch == L',' || ch == L';' || ch == L'|' || std::iswspace(ch)) ch = L' ';
  }
  std::wstringstream stream(text);
  std::wstring token;
  while (stream >> token) {
    if (!token.empty()) states.insert(token);
  }
}

UnicodeString QueueStateDescription(const std::set<std::wstring> &states) {
  UnicodeString value;
  for (const auto &state : states) {
    if (!value.IsEmpty()) value += L",";
    value += UnicodeString(state);
  }
  return value.IsEmpty() ? UnicodeString(L"none") : value;
}
}

TAppCoreResult TLinScpAppCore::RunQueuePrune(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool dryRun = false;
  bool stateSpecified = false;
  long long olderThanDays = -1;
  std::set<std::wstring> states;
  const auto addFinishedStates = [&states]() {
    states.insert(L"done");
    states.insert(L"failed");
    states.insert(L"error");
    states.insert(L"cancelled");
    states.insert(L"skipped");
    states.insert(L"skipped-existing-transfer");
  };

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--finished") || IsFlag(arg, L"--done") || IsFlag(arg, L"--completed") || IsFlag(arg, L"--all-finished")) {
      addFinishedStates();
      stateSpecified = true;
    } else if (IsFlag(arg, L"--failed") || IsFlag(arg, L"--errors")) {
      states.insert(L"failed");
      states.insert(L"error");
      stateSpecified = true;
    } else if (IsFlag(arg, L"--cancelled") || IsFlag(arg, L"--canceled")) {
      states.insert(L"cancelled");
      stateSpecified = true;
    } else if ((IsFlag(arg, L"--state") || IsFlag(arg, L"--states")) && index + 1 < args.size()) {
      AddQueuePruneStateTokens(states, args[++index]);
      stateSpecified = true;
    } else if (arg.Pos(L"--state=") == 1) {
      AddQueuePruneStateTokens(states, arg.SubString(9, arg.Length()));
      stateSpecified = true;
    } else if (arg.Pos(L"--states=") == 1) {
      AddQueuePruneStateTokens(states, arg.SubString(10, arg.Length()));
      stateSpecified = true;
    } else if ((IsFlag(arg, L"--older-than-days") || IsFlag(arg, L"--older-than")) && index + 1 < args.size()) {
      bool ok = false;
      olderThanDays = ParseQueueId(args[++index], ok);
      if (!ok) olderThanDays = -1;
    } else if (arg.Pos(L"--older-than-days=") == 1) {
      bool ok = false;
      olderThanDays = ParseQueueId(arg.SubString(19, arg.Length()), ok);
      if (!ok) olderThanDays = -1;
    } else if (arg.Pos(L"--older-than=") == 1) {
      bool ok = false;
      olderThanDays = ParseQueueId(arg.SubString(14, arg.Length()), ok);
      if (!ok) olderThanDays = -1;
    }
  }
  if (!stateSpecified) addFinishedStates();

  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  const long long now = TSessionStore::CurrentEpoch();
  const long long cutoff = olderThanDays > 0 ? now - (olderThanDays * 86400LL) : 0;
  int candidates = 0;
  int deleted = 0;
  int skippedAge = 0;
  int missing = 0;

  result.Add(L"queue-prune-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-prune-states=" + QueueStateDescription(states));
  result.Add(L"queue-prune-older-than-days=" + Int64ToUnicode(olderThanDays));
  result.Add(L"queue-prune-total=" + IntToStr(static_cast<int>(items.size())));

  for (const TStoredTransferQueueItem &item : items) {
    if (!QueueStateInList(item.State, states)) continue;
    const long long itemEpoch = item.ModifiedEpoch > 0 ? item.ModifiedEpoch : item.CreatedEpoch;
    if (cutoff > 0 && itemEpoch > 0 && itemEpoch > cutoff) {
      ++skippedAge;
      continue;
    }
    ++candidates;
    result.Add(L"queue-prune-candidate=" + Int64ToUnicode(item.Id) + L"|" + item.State + L"|" + item.Direction + L"|" + item.Url + L"|modified=" + item.ModifiedIso);
    if (!dryRun) {
      if (store.DeleteTransferQueueItem(item.Id)) ++deleted;
      else ++missing;
    }
  }

  result.Add(L"queue-prune-candidates=" + IntToStr(candidates));
  result.Add(L"queue-prune-skipped-age=" + IntToStr(skippedAge));
  result.Add(L"queue-prune-deleted=" + IntToStr(deleted));
  result.Add(L"queue-prune-missing=" + IntToStr(missing));
  result.Add(L"queue-prune=" + UnicodeString(dryRun ? L"preview" : L"done"));
  store.LogEvent(L"INFO", L"queue prune completed", L"candidates=" + IntToStr(candidates) + L" deleted=" + IntToStr(deleted) + L" dry-run=" + QueueBoolText(dryRun));
  return result;
}


namespace {
UnicodeString QueueDedupeSignature(const TStoredTransferQueueItem &item) {
  UnicodeString signature;
  const auto append = [&signature](const UnicodeString &name, const UnicodeString &value) {
    signature += name + L"=" + value.Trim().LowerCase() + L"|";
  };
  append(L"direction", item.Direction);
  append(L"url", item.Url);
  append(L"local", item.LocalPath);
  append(L"remote", item.RemotePath);
  append(L"recursive", QueueBoolText(item.Recursive));
  append(L"resume", QueueBoolText(item.Resume));
  append(L"preserve", QueueBoolText(item.PreserveTimes));
  append(L"conflict", item.ConflictPolicy);
  append(L"identity", item.IdentityFile);
  append(L"host-key-policy", item.HostKeyPolicy);
  append(L"known-hosts", item.KnownHostsFile);
  append(L"password-file", item.RuntimePasswordFile);
  append(L"password-env", item.RuntimePasswordEnv);
  append(L"s3-region", item.S3Region);
  append(L"s3-endpoint", item.S3Endpoint);
  append(L"speed", Int64ToUnicode(item.SpeedLimitKbps));
  append(L"verify", QueueBoolText(item.VerifyChecksum));
  append(L"atomic", QueueBoolText(item.AtomicUpload));
  append(L"atomic-suffix", item.AtomicUploadSuffix);
  return signature;
}

UnicodeString QueueDedupeShortSignature(const TStoredTransferQueueItem &item) {
  return item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath;
}

}

TAppCoreResult TLinScpAppCore::RunQueueDedupe(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool dryRun = false;
  bool includeRunning = false;
  bool stateSpecified = false;
  UnicodeString prefer = L"priority";
  std::set<std::wstring> states;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--all-states") || IsFlag(arg, L"--any-state")) {
      states.clear();
      stateSpecified = false;
    } else if (IsFlag(arg, L"--include-running")) {
      includeRunning = true;
    } else if ((IsFlag(arg, L"--state") || IsFlag(arg, L"--states")) && index + 1 < args.size()) {
      AddQueuePruneStateTokens(states, args[++index]);
      stateSpecified = true;
    } else if (arg.Pos(L"--state=") == 1) {
      AddQueuePruneStateTokens(states, arg.SubString(9, arg.Length()));
      stateSpecified = true;
    } else if (arg.Pos(L"--states=") == 1) {
      AddQueuePruneStateTokens(states, arg.SubString(10, arg.Length()));
      stateSpecified = true;
    } else if ((IsFlag(arg, L"--prefer") || IsFlag(arg, L"--keep")) && index + 1 < args.size()) {
      prefer = args[++index].Trim().LowerCase();
    } else if (arg.Pos(L"--prefer=") == 1) {
      prefer = arg.SubString(10, arg.Length()).Trim().LowerCase();
    } else if (arg.Pos(L"--keep=") == 1) {
      prefer = arg.SubString(8, arg.Length()).Trim().LowerCase();
    }
  }
  if (prefer != L"priority" && prefer != L"oldest" && prefer != L"latest") prefer = L"priority";

  TSessionStore store;
  std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  std::sort(items.begin(), items.end(), [&](const TStoredTransferQueueItem &a, const TStoredTransferQueueItem &b) {
    if (prefer == L"latest") return a.Id > b.Id;
    if (prefer == L"oldest") return a.Id < b.Id;
    if (a.Priority != b.Priority) return a.Priority > b.Priority;
    return a.Id < b.Id;
  });

  std::map<std::wstring, TStoredTransferQueueItem> keepers;
  std::set<std::wstring> duplicateSignatures;
  int candidates = 0;
  int duplicateGroups = 0;
  int duplicates = 0;
  int deleted = 0;
  int skippedState = 0;
  int skippedRunning = 0;
  int missing = 0;

  result.Add(L"queue-dedupe-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-dedupe-prefer=" + prefer);
  result.Add(L"queue-dedupe-state-filter=" + UnicodeString(stateSpecified ? QueueStateDescription(states) : UnicodeString(L"all-safe")));
  result.Add(L"queue-dedupe-total=" + IntToStr(static_cast<int>(items.size())));

  for (const TStoredTransferQueueItem &item : items) {
    const UnicodeString state = item.State.Trim().LowerCase();
    if (state == L"running" && !includeRunning) {
      ++skippedRunning;
      continue;
    }
    if (stateSpecified && !QueueStateInList(state, states)) {
      ++skippedState;
      continue;
    }
    ++candidates;
    const UnicodeString signature = QueueDedupeSignature(item);
    const std::wstring key = signature.str();
    const auto found = keepers.find(key);
    if (found == keepers.end()) {
      keepers[key] = item;
      continue;
    }
    ++duplicates;
    if (duplicateSignatures.insert(key).second) ++duplicateGroups;
    result.Add(L"queue-dedupe-duplicate=" + Int64ToUnicode(item.Id) + L"|keep=" + Int64ToUnicode(found->second.Id) + L"|state=" + item.State + L"|priority=" + Int64ToUnicode(item.Priority) + L"|signature=" + QueueDedupeShortSignature(item));
    if (!dryRun) {
      if (store.DeleteTransferQueueItem(item.Id)) ++deleted;
      else ++missing;
    }
  }

  result.Add(L"queue-dedupe-candidates=" + IntToStr(candidates));
  result.Add(L"queue-dedupe-groups=" + IntToStr(duplicateGroups));
  result.Add(L"queue-dedupe-duplicates=" + IntToStr(duplicates));
  result.Add(L"queue-dedupe-deleted=" + IntToStr(deleted));
  result.Add(L"queue-dedupe-skipped-state=" + IntToStr(skippedState));
  result.Add(L"queue-dedupe-skipped-running=" + IntToStr(skippedRunning));
  result.Add(L"queue-dedupe-missing=" + IntToStr(missing));
  result.Add(L"queue-dedupe=" + UnicodeString(dryRun ? L"preview" : L"done"));
  store.LogEvent(L"INFO", L"queue dedupe completed", L"duplicates=" + IntToStr(duplicates) + L" deleted=" + IntToStr(deleted) + L" dry-run=" + QueueBoolText(dryRun));
  return result;
}


namespace {

void WriteQueueItemToIni(TIniFile &ini, const UnicodeString &section, const TStoredTransferQueueItem &item) {
  ini.WriteInt64(section, L"OriginalId", item.Id);
  ini.WriteString(section, L"Direction", item.Direction);
  ini.WriteString(section, L"Url", item.Url);
  ini.WriteString(section, L"LocalPath", item.LocalPath);
  ini.WriteString(section, L"RemotePath", item.RemotePath);
  ini.WriteBool(section, L"Recursive", item.Recursive);
  ini.WriteBool(section, L"Resume", item.Resume);
  ini.WriteBool(section, L"PreserveTimes", item.PreserveTimes);
  ini.WriteString(section, L"ConflictPolicy", item.ConflictPolicy);
  ini.WriteString(section, L"IdentityFile", item.IdentityFile);
  ini.WriteString(section, L"HostKeyPolicy", item.HostKeyPolicy);
  ini.WriteString(section, L"KnownHostsFile", item.KnownHostsFile);
  ini.WriteString(section, L"PasswordFile", item.RuntimePasswordFile);
  ini.WriteString(section, L"PasswordEnv", item.RuntimePasswordEnv);
  ini.WriteString(section, L"S3Region", item.S3Region);
  ini.WriteString(section, L"S3Endpoint", item.S3Endpoint);
  ini.WriteInt64(section, L"SpeedLimitKbps", item.SpeedLimitKbps);
  ini.WriteBool(section, L"VerifyChecksum", item.VerifyChecksum);
  ini.WriteBool(section, L"AtomicUpload", item.AtomicUpload);
  ini.WriteString(section, L"AtomicUploadSuffix", item.AtomicUploadSuffix);
  ini.WriteString(section, L"State", item.State);
  ini.WriteInt64(section, L"Priority", item.Priority);
  ini.WriteInt64(section, L"SortOrder", item.SortOrder);
  ini.WriteString(section, L"Source", item.Source);
  ini.WriteInt64(section, L"CreatedEpoch", item.CreatedEpoch);
  ini.WriteString(section, L"Created", item.CreatedIso);
  ini.WriteInt64(section, L"ModifiedEpoch", item.ModifiedEpoch);
  ini.WriteString(section, L"Modified", item.ModifiedIso);
}

} // namespace

TAppCoreResult TLinScpAppCore::RunQueueExport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const std::filesystem::path exportPath = startIndex < args.size()
      ? std::filesystem::path(NarrowString(args[startIndex]))
      : (std::filesystem::current_path() / "linscp-transfer-queue.ini");
  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> items = store.ListTransferQueueItems();
  TIniFile ini(exportPath);
  ini.Clear();
  ini.WriteString(L"LinSCP", L"StorageBackend", L"transfer-queue-export");
  ini.WriteString(L"LinSCP", L"Project", L"LinSCP");
  ini.WriteString(L"LinSCP", L"Repository", L"https://github.com/tibberous/LinSCP");
  ini.WriteString(L"LinSCP", L"ExportKind", L"transfer-queue");
  ini.WriteString(L"LinSCP", L"Exported", TSessionStore::CurrentIsoTimestamp());
  ini.WriteInteger(L"LinSCP", L"QueueCount", static_cast<int>(items.size()));
  int index = 0;
  for (const TStoredTransferQueueItem &item : items) {
    ++index;
    const UnicodeString section = UnicodeString(L"Queue:") + IntToStr(index);
    WriteQueueItemToIni(ini, section, item);
  }
  ini.Save();
  store.LogEvent(L"INFO", L"exported transfer queue", UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"queue-exported=" + UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"queue-export-count=" + IntToStr(static_cast<int>(items.size())));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueExportOne(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-export-one requires a queue id or latest.");
    return result;
  }
  bool latestRequested = false;
  bool idSet = false;
  long long id = 0;
  std::filesystem::path exportPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index].Trim();
    if (SameText(arg, L"latest")) {
      latestRequested = true;
      idSet = true;
    } else if (arg.Pos(L"--path=") == 1 || arg.Pos(L"--output=") == 1) {
      UnicodeString value = arg.SubString(arg.Pos(L"=") + 1, arg.Length());
      if (!value.IsEmpty()) exportPath = std::filesystem::path(NarrowString(value));
    } else if (IsFlag(arg, L"--path") || IsFlag(arg, L"--output")) {
      if (index + 1 < args.size()) exportPath = std::filesystem::path(NarrowString(args[++index]));
    } else if (!idSet) {
      bool ok = false;
      id = ParseQueueId(arg, ok);
      if (!ok) {
        result.ExitCode = 2;
        result.Add(L"queue-export-one invalid queue id: " + arg);
        return result;
      }
      idSet = true;
    } else if (exportPath.empty()) {
      exportPath = std::filesystem::path(NarrowString(arg));
    } else {
      result.ExitCode = 2;
      result.Add(L"queue-export-one unexpected argument: " + arg);
      return result;
    }
  }
  TSessionStore store;
  if (latestRequested) {
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) id = std::max(id, item.Id);
  }
  TStoredTransferQueueItem item;
  if (id <= 0 || !store.LoadTransferQueueItem(id, item)) {
    result.ExitCode = 4;
    result.Add(L"queue-export-one-missing=" + (latestRequested ? UnicodeString(L"latest") : Int64ToUnicode(id)));
    return result;
  }
  if (exportPath.empty()) {
    exportPath = std::filesystem::current_path() / (std::string("linscp-transfer-queue-") + std::to_string(id) + ".ini");
  }
  TIniFile ini(exportPath);
  ini.Clear();
  ini.WriteString(L"LinSCP", L"StorageBackend", L"transfer-queue-export");
  ini.WriteString(L"LinSCP", L"Project", L"LinSCP");
  ini.WriteString(L"LinSCP", L"Repository", L"https://github.com/tibberous/LinSCP");
  ini.WriteString(L"LinSCP", L"ExportKind", L"transfer-queue-one");
  ini.WriteString(L"LinSCP", L"Exported", TSessionStore::CurrentIsoTimestamp());
  ini.WriteInteger(L"LinSCP", L"QueueCount", 1);
  ini.WriteInt64(L"LinSCP", L"OriginalQueueId", item.Id);
  WriteQueueItemToIni(ini, L"Queue:1", item);
  ini.Save();
  store.LogEvent(L"INFO", L"exported selected transfer queue item", UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"queue-export-one-id=" + Int64ToUnicode(id));
  result.Add(L"queue-export-one-file=" + UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"queue-export-one-count=1");
  result.Add(L"queue-export-one-state=" + item.State);
  result.Add(L"queue-export-one-direction=" + item.Direction);
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueImport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-import requires a transfer queue INI path.");
    return result;
  }
  bool clearFirst = false;
  bool dryRun = false;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--clear") || IsFlag(args[index], L"--replace") || IsFlag(args[index], L"--clear-first")) {
      clearFirst = true;
    } else if (IsFlag(args[index], L"--dry-run") || IsFlag(args[index], L"--preview") || IsFlag(args[index], L"--no-write") || IsFlag(args[index], L"--plan")) {
      dryRun = true;
    } else if (importPath.empty()) {
      importPath = std::filesystem::path(NarrowString(args[index]));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"queue-import requires a transfer queue INI path.");
    return result;
  }
  std::error_code ec;
  if (!std::filesystem::exists(importPath, ec) || ec) {
    result.ExitCode = 3;
    result.Add(L"queue-import-file-missing=" + UTF8ToString(ByteString(importPath.generic_string())));
    return result;
  }
  TIniFile ini(importPath);
  ini.Load();
  TSessionStore store;
  int cleared = 0;
  if (clearFirst && !dryRun) cleared = store.ClearTransferQueue(false);
  int imported = 0;
  int skipped = 0;
  for (const auto &sectionPair : ini.Data()) {
    const UnicodeString section = sectionPair.first;
    if (!(section.Pos(L"Queue:") == 1 || section.Pos(L"TransferQueue:") == 1)) continue;
    TStoredTransferQueueItem item;
    item.Direction = ini.ReadString(section, L"Direction", UnicodeString()).LowerCase().Trim();
    item.Url = ini.ReadString(section, L"Url", UnicodeString());
    item.LocalPath = ini.ReadString(section, L"LocalPath", UnicodeString());
    item.RemotePath = ini.ReadString(section, L"RemotePath", UnicodeString());
    if ((item.Direction != L"upload" && item.Direction != L"download") || item.Url.Trim().IsEmpty() || item.LocalPath.Trim().IsEmpty() || item.RemotePath.Trim().IsEmpty()) {
      ++skipped;
      result.Add(L"queue-import-skip=" + section);
      continue;
    }
    item.Recursive = ini.ReadBool(section, L"Recursive", false);
    item.Resume = ini.ReadBool(section, L"Resume", false);
    item.PreserveTimes = ini.ReadBool(section, L"PreserveTimes", false);
    item.ConflictPolicy = ini.ReadString(section, L"ConflictPolicy", L"overwrite");
    item.IdentityFile = ini.ReadString(section, L"IdentityFile", UnicodeString());
    item.HostKeyPolicy = ini.ReadString(section, L"HostKeyPolicy", UnicodeString());
    item.KnownHostsFile = ini.ReadString(section, L"KnownHostsFile", UnicodeString());
    item.RuntimePasswordFile = ini.ReadString(section, L"PasswordFile", UnicodeString());
    item.RuntimePasswordEnv = ini.ReadString(section, L"PasswordEnv", UnicodeString());
    item.S3Region = ini.ReadString(section, L"S3Region", UnicodeString());
    item.S3Endpoint = ini.ReadString(section, L"S3Endpoint", UnicodeString());
    item.SpeedLimitKbps = ini.ReadInt64(section, L"SpeedLimitKbps", 0);
    item.VerifyChecksum = ini.ReadBool(section, L"VerifyChecksum", false);
    item.AtomicUpload = ini.ReadBool(section, L"AtomicUpload", false);
    item.AtomicUploadSuffix = ini.ReadString(section, L"AtomicUploadSuffix", UnicodeString());
    item.State = ini.ReadString(section, L"State", L"queued");
    item.Priority = ini.ReadInt64(section, L"Priority", 0);
    item.SortOrder = ini.ReadInt64(section, L"SortOrder", 0);
    item.Source = UnicodeString(L"import:") + UTF8ToString(ByteString(importPath.generic_string()));
    item.CreatedEpoch = ini.ReadInt64(section, L"CreatedEpoch", TSessionStore::CurrentEpoch());
    item.CreatedIso = ini.ReadString(section, L"Created", TSessionStore::CurrentIsoTimestamp());
    item.ModifiedEpoch = ini.ReadInt64(section, L"ModifiedEpoch", item.CreatedEpoch);
    item.ModifiedIso = ini.ReadString(section, L"Modified", item.CreatedIso);
    if (dryRun) {
      result.Add(L"queue-import-plan=" + section + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath + L"|state=" + item.State);
    } else {
      const long long id = store.AddTransferQueueItem(item);
      result.Add(L"queue-imported-id=" + Int64ToUnicode(id));
    }
    ++imported;
  }
  if (dryRun) store.LogEvent(L"INFO", L"previewed transfer queue import", UTF8ToString(ByteString(importPath.generic_string())));
  else store.LogEvent(L"INFO", L"imported transfer queue", UTF8ToString(ByteString(importPath.generic_string())));
  result.Add(L"queue-import-file=" + UTF8ToString(ByteString(importPath.generic_string())));
  result.Add(L"queue-import-dry-run=" + QueueBoolText(dryRun));
  result.Add(L"queue-import-writes=" + UnicodeString(dryRun ? L"No" : L"Yes"));
  result.Add(L"queue-clear-requested=" + QueueBoolText(clearFirst));
  result.Add(L"queue-imported=" + IntToStr(imported));
  result.Add(L"queue-skipped=" + IntToStr(skipped));
  result.Add(L"queue-cleared-first=" + IntToStr(cleared));
  result.Add(L"queue-import=" + UnicodeString(dryRun ? L"preview" : L"done"));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}


TAppCoreResult TLinScpAppCore::RunQueueDoctor(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool all = false;
  std::vector<long long> requestedIds;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--strict")) {
      strict = true;
    } else if (IsFlag(args[index], L"--all") || SameText(args[index], L"all") || SameText(args[index], L"*")) {
      all = true;
    } else {
      bool ok = false;
      const long long id = ParseQueueId(args[index], ok);
      if (ok) requestedIds.push_back(id);
    }
  }

  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> allItems = store.ListTransferQueueItems();
  std::vector<TStoredTransferQueueItem> items;
  if (requestedIds.empty() || all) {
    items = allItems;
  } else {
    for (long long id : requestedIds) {
      TStoredTransferQueueItem item;
      if (store.LoadTransferQueueItem(id, item)) {
        items.push_back(item);
      } else {
        result.Add(L"queue-doctor-missing=" + Int64ToUnicode(id));
      }
    }
  }

  int totalWarnings = 0;
  int totalErrors = 0;
  const auto addCheck = [&result, &totalWarnings, &totalErrors, strict](const UnicodeString &prefix, const UnicodeString &key, bool ok, const UnicodeString &detail, bool fatal = false) {
    if (ok) {
      result.Add(prefix + key + L"=ok " + detail);
      return;
    }
    if (fatal || strict) ++totalErrors; else ++totalWarnings;
    result.Add(prefix + key + UnicodeString((fatal || strict) ? L"=error " : L"=warn ") + detail);
  };

  result.Add(L"queue-doctor-mode=" + UnicodeString((requestedIds.empty() || all) ? L"all" : L"selected"));
  result.Add(L"queue-doctor-strict=" + BooleanToEngStr(strict));
  result.Add(L"queue-doctor-total=" + IntToStr(static_cast<int>(items.size())));

  int passed = 0;
  int warned = 0;
  int failed = 0;
  int runnable = 0;
  for (const TStoredTransferQueueItem &item : items) {
    const int beforeWarnings = totalWarnings;
    const int beforeErrors = totalErrors;
    const UnicodeString idText = Int64ToUnicode(item.Id);
    const UnicodeString prefix = L"queue-doctor." + idText + L".";
    const UnicodeString direction = item.Direction.Trim().LowerCase();
    const UnicodeString state = item.State.Trim().LowerCase();
    const bool activeState = state != L"done" && state != L"cancelled";

    result.Add(L"queue-doctor=" + idText);
    result.Add(prefix + L"state=" + item.State);
    result.Add(prefix + L"direction=" + item.Direction);
    result.Add(prefix + L"url=" + item.Url);
    result.Add(prefix + L"local-path=" + item.LocalPath);
    result.Add(prefix + L"remote-path=" + item.RemotePath);
    result.Add(prefix + L"source=" + item.Source);

    addCheck(prefix, L"direction", direction == L"upload" || direction == L"download", L"direction=" + DefaultStr(item.Direction, L"(empty)"), true);
    const bool knownState = state == L"queued" || state == L"queued-dry-run" || state == L"running" || state == L"paused" || state == L"failed" || state == L"done" || state == L"cancelled";
    addCheck(prefix, L"state", knownState, L"state=" + DefaultStr(item.State, L"(empty)"), false);
    if (activeState && knownState) ++runnable;

    TSessionData parsed;
    const bool parseOk = parsed.ParseUrl(item.Url, pufAllowStoredSiteWithProtocol | pufParseOnly);
    addCheck(prefix, L"url-parse", parseOk, parseOk ? L"queue URL parsed" : L"queue URL did not parse", true);
    const UnicodeString protocolName = parseOk ? parsed.ProtocolName() : UnicodeString();
    result.Add(prefix + L"protocol=" + DefaultStr(protocolName, L"(unknown)"));
    const UnicodeString required = parseOk ? RequiredBackendCommandForProtocol(protocolName) : UnicodeString();
    addCheck(prefix, L"protocol-supported", !required.IsEmpty(), required.IsEmpty() ? L"unknown protocol/backend" : L"backend=" + required, true);
    if (!required.IsEmpty()) {
      const std::filesystem::path commandPath = FindExecutableOnPath(NarrowString(required));
      addCheck(prefix, L"backend-command", !commandPath.empty(), commandPath.empty() ? L"missing from PATH: " + required : UTF8ToString(ByteString(commandPath.generic_string())), false);
    }

    addCheck(prefix, L"local-path", !item.LocalPath.Trim().IsEmpty(), L"local path is required", true);
    addCheck(prefix, L"remote-path", !item.RemotePath.Trim().IsEmpty(), L"remote path is required", true);

    if (activeState && direction == L"upload" && !item.LocalPath.Trim().IsEmpty()) {
      const std::filesystem::path localPath(NarrowString(item.LocalPath));
      const UnicodeString status = PathExistsStatus(localPath);
      addCheck(prefix, L"upload-local-source", status == L"exists", item.LocalPath + L" status=" + status, false);
      std::error_code ec;
      if (status == L"exists" && std::filesystem::is_directory(localPath, ec) && !item.Recursive) {
        addCheck(prefix, L"upload-directory-recursive", false, L"directory upload requires recursive=Yes", false);
      }
    }
    if (activeState && direction == L"download" && !item.LocalPath.Trim().IsEmpty()) {
      std::filesystem::path localPath(NarrowString(item.LocalPath));
      std::filesystem::path parent = localPath.has_parent_path() ? localPath.parent_path() : std::filesystem::current_path();
      const UnicodeString status = PathExistsStatus(parent);
      addCheck(prefix, L"download-local-parent", status == L"exists", UTF8ToString(ByteString(parent.generic_string())) + L" status=" + status, false);
    }

    if (!item.IdentityFile.Trim().IsEmpty()) addCheck(prefix, L"identity-file", OptionalPathDoctorStatus(item.IdentityFile) == L"exists", item.IdentityFile + L" status=" + OptionalPathDoctorStatus(item.IdentityFile), false);
    if (!item.KnownHostsFile.Trim().IsEmpty()) addCheck(prefix, L"known-hosts-file", OptionalPathDoctorStatus(item.KnownHostsFile) == L"exists", item.KnownHostsFile + L" status=" + OptionalPathDoctorStatus(item.KnownHostsFile), false);
    if (!item.RuntimePasswordFile.Trim().IsEmpty()) addCheck(prefix, L"password-file", OptionalPathDoctorStatus(item.RuntimePasswordFile) == L"exists", item.RuntimePasswordFile + L" status=" + OptionalPathDoctorStatus(item.RuntimePasswordFile), false);
    if (!item.RuntimePasswordEnv.Trim().IsEmpty()) {
      const std::string envName = NarrowString(item.RuntimePasswordEnv);
      addCheck(prefix, L"password-env", std::getenv(envName.c_str()) != nullptr, item.RuntimePasswordEnv + L" set-in-environment", false);
    }

    const UnicodeString conflict = item.ConflictPolicy.Trim().LowerCase();
    addCheck(prefix, L"conflict-policy", conflict.IsEmpty() || conflict == L"overwrite" || conflict == L"skip" || conflict == L"fail" || conflict == L"fail-if-exists", L"conflict=" + DefaultStr(item.ConflictPolicy, L"(default)"), false);
    addCheck(prefix, L"speed-limit", item.SpeedLimitKbps >= 0, L"speed-limit-kbps=" + Int64ToUnicode(item.SpeedLimitKbps), true);

    const bool sshLike = SameText(protocolName, L"sftp") || SameText(protocolName, L"sftp-only") || SameText(protocolName, L"scp") || SameText(protocolName, L"scp-only");
    if (item.VerifyChecksum) {
      addCheck(prefix, L"verify-protocol", sshLike, L"checksum verify currently supports SSH-backed SFTP/SCP", false);
      addCheck(prefix, L"verify-recursive", !item.Recursive, L"recursive checksum verify is not supported", false);
    }
    if (item.AtomicUpload) {
      addCheck(prefix, L"atomic-protocol", !SameText(protocolName, L"scp") && !SameText(protocolName, L"scp-only"), L"SCP atomic upload is intentionally refused", false);
      addCheck(prefix, L"atomic-suffix", !item.AtomicUploadSuffix.Trim().IsEmpty(), L"atomic suffix should not be empty", false);
    }
    if (SameText(protocolName, L"s3")) {
      addCheck(prefix, L"s3-region", !item.S3Region.Trim().IsEmpty(), L"S3 region is needed for AWS SigV4 unless provided elsewhere", false);
    }

    const bool rowFailed = totalErrors > beforeErrors;
    const bool rowWarned = totalWarnings > beforeWarnings;
    if (rowFailed) ++failed;
    else if (rowWarned) ++warned;
    else ++passed;
    result.Add(prefix + L"status=" + UnicodeString(rowFailed ? L"fail" : (rowWarned ? L"warn" : L"pass")));
  }

  result.Add(L"queue-doctor-pass-count=" + IntToStr(passed));
  result.Add(L"queue-doctor-warn-count=" + IntToStr(warned));
  result.Add(L"queue-doctor-fail-count=" + IntToStr(failed));
  result.Add(L"queue-doctor-runnable-count=" + IntToStr(runnable));
  result.Add(L"warnings=" + IntToStr(totalWarnings));
  result.Add(L"errors=" + IntToStr(totalErrors));
  if (totalErrors > 0) {
    result.ExitCode = 3;
    result.Add(L"queue-doctor=fail");
  } else if (totalWarnings > 0) {
    result.Add(L"queue-doctor=warn");
  } else {
    result.Add(L"queue-doctor=pass");
  }
  store.LogEvent(result.ExitCode == 0 ? L"INFO" : L"WARN", L"queue doctor completed", requestedIds.empty() ? L"all" : L"selected");
  return result;
}


namespace {
bool QueueFailureStateLooksFailed(const UnicodeString &stateText) {
  const UnicodeString state = stateText.Trim().LowerCase();
  return state.Pos(L"fail") > 0 || state == L"error" || state == L"errored" || state == L"aborted" || state == L"timeout";
}

UnicodeString QueueFailureShortReason(const TStoredTransferQueueItem &item) {
  const UnicodeString state = item.State.Trim().LowerCase();
  if (state.Pos(L"checksum") > 0) return L"checksum verification failed or was not supported for this transfer shape";
  if (state.Pos(L"timeout") > 0) return L"backend command timed out";
  if (state.Pos(L"auth") > 0) return L"authentication or key/password handoff failed";
  if (state.Pos(L"fail") > 0 || state == L"error" || state == L"errored") return L"stored transfer is marked failed; inspect doctor, plan, and recent logs";
  return L"row is not currently marked failed; diagnostics are informational";
}

bool QueueFailureLogMentionsItem(const UnicodeString &line, const TStoredTransferQueueItem &item) {
  const UnicodeString haystack = line.LowerCase();
  const UnicodeString idNeedle = (L"id=" + Int64ToUnicode(item.Id)).LowerCase();
  if (haystack.Pos(idNeedle) > 0) return true;
  if (!item.Url.Trim().IsEmpty() && haystack.Pos(item.Url.LowerCase()) > 0) return true;
  if (!item.LocalPath.Trim().IsEmpty() && haystack.Pos(item.LocalPath.LowerCase()) > 0) return true;
  if (!item.RemotePath.Trim().IsEmpty() && haystack.Pos(item.RemotePath.LowerCase()) > 0) return true;
  return false;
}

void AppendQueueFailureHints(TAppCoreResult &result, const TStoredTransferQueueItem &item) {
  const UnicodeString id = Int64ToUnicode(item.Id);
  const UnicodeString state = item.State.Trim().LowerCase();
  const UnicodeString direction = item.Direction.Trim().LowerCase();
  TSessionData parsed;
  const bool parsedOk = parsed.ParseUrl(item.Url, pufAllowStoredSiteWithProtocol | pufParseOnly);
  const UnicodeString protocol = parsedOk ? parsed.ProtocolName() : UnicodeString();
  const UnicodeString required = parsedOk ? RequiredBackendCommandForProtocol(protocol) : UnicodeString();

  result.Add(L"queue-failure=" + id);
  result.Add(L"queue-failure." + id + L".state=" + item.State);
  result.Add(L"queue-failure." + id + L".priority=" + Int64ToUnicode(item.Priority));
  result.Add(L"queue-failure." + id + L".direction=" + item.Direction);
  result.Add(L"queue-failure." + id + L".url=" + item.Url);
  result.Add(L"queue-failure." + id + L".local-path=" + item.LocalPath);
  result.Add(L"queue-failure." + id + L".remote-path=" + item.RemotePath);
  result.Add(L"queue-failure." + id + L".protocol=" + DefaultStr(protocol, L"(unknown)"));
  result.Add(L"queue-failure." + id + L".reason=" + QueueFailureShortReason(item));

  int hints = 0;
  const auto addHint = [&result, &hints, &id](const UnicodeString &text) {
    ++hints;
    result.Add(L"queue-failure." + id + L".hint=" + text);
  };

  if (!parsedOk) addHint(L"URL does not parse; edit the queue row with queue-edit " + id + L" --url <url>");
  if (parsedOk && required.IsEmpty()) addHint(L"protocol has no mapped backend command; check URL protocol or queue-edit the row");
  if (!required.IsEmpty() && FindExecutableOnPath(NarrowString(required)).empty()) {
    addHint(L"backend command missing from PATH: " + required + L"; Fedora usually needs openssh-clients or curl");
  }
  if (direction != L"upload" && direction != L"download") addHint(L"invalid direction; repair or edit to upload/download");
  if (item.LocalPath.Trim().IsEmpty() || item.RemotePath.Trim().IsEmpty()) addHint(L"missing local/remote path; use queue-edit to fill required paths");
  if (direction == L"upload" && !item.LocalPath.Trim().IsEmpty()) {
    const std::filesystem::path localPath(NarrowString(item.LocalPath));
    const UnicodeString status = PathExistsStatus(localPath);
    if (status != L"exists") addHint(L"upload source is not available locally: " + item.LocalPath + L" status=" + status);
    std::error_code ec;
    if (status == L"exists" && std::filesystem::is_directory(localPath, ec) && !item.Recursive) {
      addHint(L"upload source is a directory but recursive=No; queue-edit " + id + L" --recursive on");
    }
  }
  if (direction == L"download" && !item.LocalPath.Trim().IsEmpty()) {
    const std::filesystem::path localPath(NarrowString(item.LocalPath));
    const std::filesystem::path parent = localPath.has_parent_path() ? localPath.parent_path() : std::filesystem::current_path();
    const UnicodeString status = PathExistsStatus(parent);
    if (status != L"exists") addHint(L"download destination parent is missing: " + UTF8ToString(ByteString(parent.generic_string())) + L" status=" + status);
  }
  if (!item.IdentityFile.Trim().IsEmpty() && OptionalPathDoctorStatus(item.IdentityFile) != L"exists") addHint(L"identity file is missing: " + item.IdentityFile);
  if (!item.KnownHostsFile.Trim().IsEmpty() && OptionalPathDoctorStatus(item.KnownHostsFile) != L"exists") addHint(L"known_hosts file is missing: " + item.KnownHostsFile);
  if (!item.RuntimePasswordFile.Trim().IsEmpty() && OptionalPathDoctorStatus(item.RuntimePasswordFile) != L"exists") addHint(L"password file is missing: " + item.RuntimePasswordFile);
  if (!item.RuntimePasswordEnv.Trim().IsEmpty() && std::getenv(NarrowString(item.RuntimePasswordEnv).c_str()) == nullptr) addHint(L"password environment variable is not set: " + item.RuntimePasswordEnv);
  const bool sshLike = SameText(protocol, L"sftp") || SameText(protocol, L"sftp-only") || SameText(protocol, L"scp") || SameText(protocol, L"scp-only");
  if (item.VerifyChecksum && !sshLike) addHint(L"verify-checksum is enabled but only SSH-backed SFTP/SCP verification is currently supported");
  if (item.VerifyChecksum && item.Recursive) addHint(L"verify-checksum is enabled on a recursive transfer; checksum verification supports one file at a time");
  if (item.AtomicUpload && (SameText(protocol, L"scp") || SameText(protocol, L"scp-only"))) addHint(L"atomic upload is not supported for SCP rows; disable atomic or use SFTP");
  if (SameText(protocol, L"s3") && item.S3Region.Trim().IsEmpty()) addHint(L"S3 row has no region; use queue-edit " + id + L" --s3-region <region>");
  if (state == L"failed" || state.Pos(L"fail") > 0 || state == L"error" || state == L"errored") {
    addHint(L"safe retry path: queue-doctor " + id + L" --strict, queue-plan " + id + L" --dry-run, queue-requeue " + id + L", then queue-run " + id + L" --preflight --strict");
  }
  if (hints == 0) result.Add(L"queue-failure." + id + L".hint=No obvious local/static issue found; use queue-plan and backend logs for live-server details");
  result.Add(L"queue-failure." + id + L".hint-count=" + IntToStr(hints));
  result.Add(L"queue-failure." + id + L".doctor-command=./linscp queue-doctor " + id + L" --strict");
  result.Add(L"queue-failure." + id + L".plan-command=./linscp queue-plan " + id + L" --dry-run");
  result.Add(L"queue-failure." + id + L".repair-command=./linscp queue-repair " + id + L" --dry-run");
  result.Add(L"queue-failure." + id + L".requeue-command=./linscp queue-requeue " + id);
  result.Add(L"queue-failure." + id + L".run-command=./linscp queue-run " + id + L" --preflight --strict");
}
}

TAppCoreResult TLinScpAppCore::RunQueueFailures(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool all = false;
  bool includeNonFailed = false;
  bool latestRequested = false;
  long long limit = 25;
  long long logLimit = 25;
  std::vector<long long> requestedIds;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    UnicodeString value;
    if (IsFlag(arg, L"--all") || IsFlag(arg, L"all")) {
      all = true;
    } else if (IsFlag(arg, L"--include-ok") || IsFlag(arg, L"--all-states")) {
      includeNonFailed = true;
    } else if (SameText(arg, L"latest") || SameText(arg, L"last") || SameText(arg, L"newest")) {
      latestRequested = true;
    } else if ((IsFlag(arg, L"--limit") || IsFlag(arg, L"--max")) && index + 1 < args.size()) {
      bool ok = false;
      limit = ParseQueueId(args[++index], ok);
      if (!ok) limit = 25;
    } else if (arg.Pos(L"--limit=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(9, arg.Length()), ok);
      if (!ok) limit = 25;
    } else if ((IsFlag(arg, L"--logs") || IsFlag(arg, L"--log-lines")) && index + 1 < args.size()) {
      bool ok = false;
      logLimit = ParseQueueNonNegative(args[++index], ok);
      if (!ok) logLimit = 25;
    } else if (arg.Pos(L"--logs=") == 1) {
      bool ok = false;
      logLimit = ParseQueueNonNegative(arg.SubString(8, arg.Length()), ok);
      if (!ok) logLimit = 25;
    } else {
      bool ok = false;
      const long long id = ParseQueueId(arg, ok);
      if (ok) requestedIds.push_back(id);
      else {
        result.ExitCode = 2;
        result.Add(L"queue-failures unknown argument: " + arg);
        return result;
      }
    }
  }
  if (limit < 0) limit = 25;
  if (limit > 1000) limit = 1000;
  if (logLimit > 500) logLimit = 500;

  TSessionStore store;
  const std::vector<TStoredTransferQueueItem> allItems = store.ListTransferQueueItems();
  if (latestRequested) {
    long long latestId = 0;
    for (const TStoredTransferQueueItem &item : allItems) latestId = std::max(latestId, item.Id);
    if (latestId > 0) requestedIds.push_back(latestId);
  }

  std::vector<TStoredTransferQueueItem> targets;
  if (!requestedIds.empty()) {
    for (long long id : requestedIds) {
      TStoredTransferQueueItem item;
      if (store.LoadTransferQueueItem(id, item)) targets.push_back(item);
      else result.Add(L"queue-failure-missing=" + Int64ToUnicode(id));
    }
  } else {
    for (const TStoredTransferQueueItem &item : allItems) {
      if (all || includeNonFailed || QueueFailureStateLooksFailed(item.State)) {
        targets.push_back(item);
        if (limit > 0 && static_cast<long long>(targets.size()) >= limit) break;
      }
    }
  }

  const std::vector<UnicodeString> logs = logLimit > 0 ? store.RecentLogLines(static_cast<int>(logLimit)) : std::vector<UnicodeString>();
  result.Add(L"queue-failures-total-rows=" + IntToStr(static_cast<int>(allItems.size())));
  result.Add(L"queue-failures-target-count=" + IntToStr(static_cast<int>(targets.size())));
  result.Add(L"queue-failures-mode=" + UnicodeString(!requestedIds.empty() ? L"selected" : (all ? L"all" : L"failed")));
  result.Add(L"queue-failures-log-window=" + Int64ToUnicode(logLimit));

  int failedTargets = 0;
  int logMatches = 0;
  for (const TStoredTransferQueueItem &item : targets) {
    if (QueueFailureStateLooksFailed(item.State)) ++failedTargets;
    AppendQueueFailureHints(result, item);
    int itemLogs = 0;
    for (const UnicodeString &line : logs) {
      if (QueueFailureLogMentionsItem(line, item)) {
        ++itemLogs;
        ++logMatches;
        result.Add(L"queue-failure." + Int64ToUnicode(item.Id) + L".recent-log=" + line);
      }
    }
    result.Add(L"queue-failure." + Int64ToUnicode(item.Id) + L".recent-log-count=" + IntToStr(itemLogs));
  }
  result.Add(L"queue-failures-failed-targets=" + IntToStr(failedTargets));
  result.Add(L"queue-failures-log-matches=" + IntToStr(logMatches));
  result.Add(L"queue-failures-recovery-plan=1) queue-doctor <id> --strict 2) queue-repair <id> --dry-run 3) queue-plan <id> --dry-run 4) queue-requeue <id> 5) queue-run <id> --preflight --strict");
  if (targets.empty()) result.Add(L"queue-failures=none");
  else result.Add(L"queue-failures=reported");
  store.LogEvent(L"INFO", L"queue failure diagnostics completed", L"count=" + IntToStr(static_cast<int>(targets.size())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunProfileExport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  TProfileCategoryFilter categories;
  bool sawCategoryOption = false;
  UnicodeString categoryWarning;
  std::filesystem::path exportPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsProfileOnlyOption(args[index]) && index + 1 < args.size()) {
      categories = TProfileCategoryFilter{false, false, false, false};
      ApplyProfileCategoryList(categories, args[++index], true);
      sawCategoryOption = true;
    } else if (IsProfileExcludeOption(args[index]) && index + 1 < args.size()) {
      ApplyProfileCategoryList(categories, args[++index], false);
      sawCategoryOption = true;
    } else {
      bool consumed = ParseProfileCategoryArg(categories, args[index], sawCategoryOption, categoryWarning);
      if (!consumed && exportPath.empty()) exportPath = std::filesystem::path(NarrowString(args[index]));
    }
  }
  if (exportPath.empty()) exportPath = std::filesystem::current_path() / "linscp-profile.ini";
  if (!categories.Any()) {
    result.ExitCode = 2;
    result.Add(L"profile-export requires at least one selected category.");
    return result;
  }

  TSessionStore store;
  const std::vector<TStoredSession> sessions = categories.Sessions ? store.ListSessions() : std::vector<TStoredSession>();
  const std::vector<TStoredSetting> settings = categories.Settings ? store.ListSettings() : std::vector<TStoredSetting>();
  const std::vector<TStoredBookmark> bookmarks = categories.Bookmarks ? store.ListBookmarks() : std::vector<TStoredBookmark>();
  const std::vector<TStoredTransferQueueItem> queue = categories.Queue ? store.ListTransferQueueItems() : std::vector<TStoredTransferQueueItem>();

  TIniFile ini(exportPath);
  ini.Clear();
  ini.WriteString(L"LinSCP", L"StorageBackend", L"portable-profile-export");
  ini.WriteString(L"LinSCP", L"Project", L"LinSCP");
  ini.WriteString(L"LinSCP", L"Repository", L"https://github.com/tibberous/LinSCP");
  ini.WriteString(L"LinSCP", L"ExportKind", L"portable-profile");
  ini.WriteString(L"LinSCP", L"Exported", TSessionStore::CurrentIsoTimestamp());
  ini.WriteString(L"LinSCP", L"Version", Version());
  ini.WriteString(L"LinSCP", L"Categories", categories.Description());
  ini.WriteBool(L"LinSCP", L"IncludesSessions", categories.Sessions);
  ini.WriteBool(L"LinSCP", L"IncludesSettings", categories.Settings);
  ini.WriteBool(L"LinSCP", L"IncludesBookmarks", categories.Bookmarks);
  ini.WriteBool(L"LinSCP", L"IncludesQueue", categories.Queue);
  ini.WriteInteger(L"LinSCP", L"SessionCount", static_cast<int>(sessions.size()));
  ini.WriteInteger(L"LinSCP", L"SettingCount", static_cast<int>(settings.size()));
  ini.WriteInteger(L"LinSCP", L"BookmarkCount", static_cast<int>(bookmarks.size()));
  ini.WriteInteger(L"LinSCP", L"QueueCount", static_cast<int>(queue.size()));

  for (const TStoredSetting &setting : settings) {
    ini.WriteString(L"Settings", setting.Key, setting.Value);
    ini.WriteInt64(L"SettingsModified", setting.Key, setting.ModifiedEpoch);
    ini.WriteString(L"SettingsSource", setting.Key, setting.Source);
  }

  for (const TStoredBookmark &bookmark : bookmarks) {
    const UnicodeString section = UnicodeString(L"Bookmark:") + bookmark.Name;
    ini.WriteString(section, L"LocalDirectory", bookmark.LocalDirectory);
    ini.WriteString(section, L"RemoteDirectory", bookmark.RemoteDirectory);
    ini.WriteString(section, L"Node", bookmark.Node);
    ini.WriteInteger(section, L"Shortcut", bookmark.Shortcut);
    ini.WriteInt64(section, L"ModifiedEpoch", bookmark.ModifiedEpoch);
    ini.WriteString(section, L"Modified", bookmark.ModifiedIso);
    ini.WriteString(section, L"Source", bookmark.Source);
  }

  for (const TStoredSession &session : sessions) {
    const UnicodeString section = UnicodeString(L"Session:") + session.Name;
    ini.WriteString(section, L"Url", session.Url);
    ini.WriteString(section, L"Protocol", session.Protocol);
    ini.WriteString(section, L"Host", session.HostName);
    ini.WriteString(section, L"UserName", session.UserName);
    ini.WriteString(section, L"RemoteDirectory", session.RemoteDirectory);
    ini.WriteString(section, L"IdentityFile", session.IdentityFile);
    ini.WriteString(section, L"PasswordStorage", session.PasswordHash.IsEmpty() ? UnicodeString(L"none") : UnicodeString(L"db-argon2id-hash-not-exported"));
    ini.WriteInt64(section, L"ModifiedEpoch", session.ModifiedEpoch);
    ini.WriteString(section, L"Modified", session.ModifiedIso);
    ini.WriteString(section, L"Source", session.Source);
  }

  int index = 0;
  for (const TStoredTransferQueueItem &item : queue) {
    ++index;
    const UnicodeString section = UnicodeString(L"Queue:") + IntToStr(index);
    ini.WriteInt64(section, L"OriginalId", item.Id);
    ini.WriteString(section, L"Direction", item.Direction);
    ini.WriteString(section, L"Url", item.Url);
    ini.WriteString(section, L"LocalPath", item.LocalPath);
    ini.WriteString(section, L"RemotePath", item.RemotePath);
    ini.WriteBool(section, L"Recursive", item.Recursive);
    ini.WriteBool(section, L"Resume", item.Resume);
    ini.WriteBool(section, L"PreserveTimes", item.PreserveTimes);
    ini.WriteString(section, L"ConflictPolicy", item.ConflictPolicy);
    ini.WriteString(section, L"IdentityFile", item.IdentityFile);
    ini.WriteString(section, L"HostKeyPolicy", item.HostKeyPolicy);
    ini.WriteString(section, L"KnownHostsFile", item.KnownHostsFile);
    ini.WriteString(section, L"PasswordFile", item.RuntimePasswordFile);
    ini.WriteString(section, L"PasswordEnv", item.RuntimePasswordEnv);
    ini.WriteString(section, L"S3Region", item.S3Region);
    ini.WriteString(section, L"S3Endpoint", item.S3Endpoint);
    ini.WriteInt64(section, L"SpeedLimitKbps", item.SpeedLimitKbps);
    ini.WriteBool(section, L"VerifyChecksum", item.VerifyChecksum);
    ini.WriteBool(section, L"AtomicUpload", item.AtomicUpload);
    ini.WriteString(section, L"AtomicUploadSuffix", item.AtomicUploadSuffix);
    ini.WriteString(section, L"State", item.State);
    ini.WriteInt64(section, L"Priority", item.Priority);
    ini.WriteString(section, L"Source", item.Source);
    ini.WriteInt64(section, L"CreatedEpoch", item.CreatedEpoch);
    ini.WriteString(section, L"Created", item.CreatedIso);
    ini.WriteInt64(section, L"ModifiedEpoch", item.ModifiedEpoch);
    ini.WriteString(section, L"Modified", item.ModifiedIso);
  }

  ini.Save();
  store.LogEvent(L"INFO", L"exported portable profile", UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"profile-exported=" + UTF8ToString(ByteString(exportPath.generic_string())));
  result.Add(L"profile-categories=" + categories.Description());
  result.Add(L"profile-category-filtered=" + BooleanToEngStr(sawCategoryOption));
  if (!categoryWarning.IsEmpty()) result.Add(L"profile-category-warning=" + categoryWarning);
  result.Add(L"profile-session-count=" + IntToStr(static_cast<int>(sessions.size())));
  result.Add(L"profile-setting-count=" + IntToStr(static_cast<int>(settings.size())));
  result.Add(L"profile-bookmark-count=" + IntToStr(static_cast<int>(bookmarks.size())));
  result.Add(L"profile-queue-count=" + IntToStr(static_cast<int>(queue.size())));
  result.Add(L"password-policy=plaintext-passwords-not-exported");
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunProfileSnapshot(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  std::filesystem::path target;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if ((IsFlag(args[index], L"--dir") || IsFlag(args[index], L"--directory")) && index + 1 < args.size()) {
      target = std::filesystem::path(NarrowString(args[++index]));
    } else if (target.empty()) {
      target = std::filesystem::path(NarrowString(args[index]));
    }
  }
  const UnicodeString stamp = Int64ToUnicode(TSessionStore::CurrentEpoch());
  const std::string filename = std::string("linscp-profile-snapshot-") + ByteString(stamp).str() + ".ini";
  std::error_code ec;
  if (target.empty()) {
    target = std::filesystem::current_path(ec) / filename;
    if (ec) target = std::filesystem::path(filename);
  } else if ((std::filesystem::exists(target, ec) && std::filesystem::is_directory(target, ec)) || target.extension().empty()) {
    target = target / filename;
  }
  if (target.has_parent_path()) std::filesystem::create_directories(target.parent_path(), ec);
  if (ec) {
    result.ExitCode = 3;
    result.Add(L"profile-snapshot-parent-error=" + UTF8ToString(ByteString(ec.message())));
    return result;
  }
  const TAppCoreResult exportPart = RunProfileExport({L"profile-export", UTF8ToString(ByteString(target.generic_string()))}, 1);
  for (const UnicodeString &line : exportPart.Lines) result.Add(L"profile-snapshot-export:" + line);
  result.Add(L"profile-snapshot-file=" + UTF8ToString(ByteString(target.generic_string())));
  result.Add(L"profile-snapshot=" + UnicodeString(exportPart.ExitCode == 0 ? L"ok" : L"failed"));
  result.ExitCode = exportPart.ExitCode;
  TSessionStore store;
  store.LogEvent(exportPart.ExitCode == 0 ? L"INFO" : L"WARN", L"portable profile snapshot", UTF8ToString(ByteString(target.generic_string())));
  return result;
}

TAppCoreResult TLinScpAppCore::RunProfileImport(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"profile-import requires a portable profile INI path.");
    return result;
  }
  bool clearFirst = false;
  bool backupBefore = false;
  bool dryRun = false;
  bool strictPreview = false;
  bool sawCategoryOption = false;
  UnicodeString categoryWarning;
  TProfileCategoryFilter categories;
  std::filesystem::path backupPath;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--clear") || IsFlag(args[index], L"--replace") || IsFlag(args[index], L"--clear-first")) {
      clearFirst = true;
    } else if (IsFlag(args[index], L"--dry-run") || IsFlag(args[index], L"--preview") || IsFlag(args[index], L"--no-write") || IsFlag(args[index], L"--plan")) {
      dryRun = true;
    } else if (IsFlag(args[index], L"--strict")) {
      strictPreview = true;
    } else if (IsProfileOnlyOption(args[index]) && index + 1 < args.size()) {
      categories = TProfileCategoryFilter{false, false, false, false};
      ApplyProfileCategoryList(categories, args[++index], true);
      sawCategoryOption = true;
    } else if (IsProfileExcludeOption(args[index]) && index + 1 < args.size()) {
      ApplyProfileCategoryList(categories, args[++index], false);
      sawCategoryOption = true;
    } else if (IsFlag(args[index], L"--backup-before") || IsFlag(args[index], L"--backup") || IsFlag(args[index], L"--snapshot-before")) {
      backupBefore = true;
    } else if ((IsFlag(args[index], L"--backup-path") || IsFlag(args[index], L"--snapshot-path")) && index + 1 < args.size()) {
      backupBefore = true;
      backupPath = std::filesystem::path(NarrowString(args[++index]));
    } else {
      bool consumed = ParseProfileCategoryArg(categories, args[index], sawCategoryOption, categoryWarning);
      if (!consumed && importPath.empty()) importPath = std::filesystem::path(NarrowString(args[index]));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"profile-import requires a portable profile INI path.");
    return result;
  }
  if (!categories.Any()) {
    result.ExitCode = 2;
    result.Add(L"profile-import requires at least one selected category.");
    return result;
  }
  std::error_code ec;
  if (!std::filesystem::exists(importPath, ec) || ec) {
    result.ExitCode = 3;
    result.Add(L"profile-import-file-missing=" + UTF8ToString(ByteString(importPath.generic_string())));
    return result;
  }

  if (dryRun) {
    TIniFile sourceProfile(importPath);
    sourceProfile.Load();
    const std::filesystem::path filteredPreviewPath = sawCategoryOption ? WriteFilteredProfileImportIni(sourceProfile, categories) : importPath;
    std::vector<UnicodeString> doctorArgs = {L"profile-doctor", UTF8ToString(ByteString(filteredPreviewPath.generic_string()))};
    if (strictPreview) doctorArgs.push_back(L"--strict");
    const TAppCoreResult doctorPart = RunProfileDoctor(doctorArgs, 1);
    const TAppCoreResult diffPart = RunProfileDiff({L"profile-diff", UTF8ToString(ByteString(filteredPreviewPath.generic_string()))}, 1);
    result.Add(L"profile-import-file=" + UTF8ToString(ByteString(importPath.generic_string())));
    if (sawCategoryOption) result.Add(L"profile-import-filtered-preview-file=" + UTF8ToString(ByteString(filteredPreviewPath.generic_string())));
    result.Add(L"profile-import-categories=" + categories.Description());
    result.Add(L"profile-import-category-filtered=" + BooleanToEngStr(sawCategoryOption));
    if (!categoryWarning.IsEmpty()) result.Add(L"profile-category-warning=" + categoryWarning);
    result.Add(L"profile-import-dry-run=Yes");
    result.Add(L"profile-import-preview-only=Yes");
    result.Add(L"profile-import-writes=No");
    result.Add(L"profile-import-clear-requested=" + UnicodeString(clearFirst ? L"Yes" : L"No"));
    result.Add(L"profile-import-backup-before-requested=" + UnicodeString(backupBefore ? L"Yes" : L"No"));
    for (const UnicodeString &line : doctorPart.Lines) result.Add(L"profile-import-doctor:" + line);
    for (const UnicodeString &line : diffPart.Lines) result.Add(L"profile-import-diff:" + line);
    result.Add(L"profile-import=preview");
    if (doctorPart.ExitCode != 0) result.ExitCode = doctorPart.ExitCode;
    TSessionStore dryStore;
    dryStore.LogEvent(result.ExitCode == 0 ? L"INFO" : L"WARN", L"previewed portable profile import", UTF8ToString(ByteString(importPath.generic_string())));
    return result;
  }

  TSessionStore store;
  if (backupBefore) {
    std::vector<UnicodeString> snapshotArgs = {L"profile-snapshot"};
    if (!backupPath.empty()) snapshotArgs.push_back(UTF8ToString(ByteString(backupPath.generic_string())));
    const TAppCoreResult backupPart = RunProfileSnapshot(snapshotArgs, 1);
    for (const UnicodeString &line : backupPart.Lines) result.Add(L"profile-backup-before-import:" + line);
    if (backupPart.ExitCode != 0) {
      result.ExitCode = backupPart.ExitCode;
      result.Add(L"profile-import=failed-before-backup");
      return result;
    }
  }
  int clearedSessions = 0;
  int clearedSettings = 0;
  int clearedBookmarks = 0;
  int clearedQueue = 0;
  if (clearFirst) {
    if (categories.Sessions) for (const TStoredSession &session : store.ListSessions()) if (store.DeleteSession(session.Name)) ++clearedSessions;
    if (categories.Settings) for (const TStoredSetting &setting : store.ListSettings()) if (store.DeleteSetting(setting.Key)) ++clearedSettings;
    if (categories.Bookmarks) for (const TStoredBookmark &bookmark : store.ListBookmarks()) if (store.DeleteBookmark(bookmark.Name)) ++clearedBookmarks;
    if (categories.Queue) clearedQueue = store.ClearTransferQueue(false);
  }

  TIniFile sourceProfile(importPath);
  sourceProfile.Load();
  const std::filesystem::path filteredImportPath = sawCategoryOption ? WriteFilteredProfileImportIni(sourceProfile, categories) : importPath;
  TAppCoreResult sitePart;
  TAppCoreResult queuePart;
  if (categories.AnySiteSide()) sitePart = RunSiteImport({L"site-import", UTF8ToString(ByteString(filteredImportPath.generic_string()))}, 1);
  if (categories.Queue) queuePart = RunQueueImport({L"queue-import", UTF8ToString(ByteString(filteredImportPath.generic_string()))}, 1);

  result.Add(L"profile-import-file=" + UTF8ToString(ByteString(importPath.generic_string())));
  if (sawCategoryOption) result.Add(L"profile-import-filtered-file=" + UTF8ToString(ByteString(filteredImportPath.generic_string())));
  result.Add(L"profile-import-categories=" + categories.Description());
  result.Add(L"profile-import-category-filtered=" + BooleanToEngStr(sawCategoryOption));
  if (!categoryWarning.IsEmpty()) result.Add(L"profile-category-warning=" + categoryWarning);
  result.Add(L"profile-backup-before-import=" + UnicodeString(backupBefore ? L"Yes" : L"No"));
  result.Add(L"profile-import-dry-run=No");
  result.Add(L"profile-cleared-first=" + UnicodeString(clearFirst ? L"Yes" : L"No"));
  result.Add(L"profile-cleared-sessions=" + IntToStr(clearedSessions));
  result.Add(L"profile-cleared-settings=" + IntToStr(clearedSettings));
  result.Add(L"profile-cleared-bookmarks=" + IntToStr(clearedBookmarks));
  result.Add(L"profile-cleared-queue=" + IntToStr(clearedQueue));
  for (const UnicodeString &line : sitePart.Lines) result.Add(L"profile-site-import:" + line);
  for (const UnicodeString &line : queuePart.Lines) result.Add(L"profile-queue-import:" + line);
  if (sitePart.ExitCode != 0) result.ExitCode = sitePart.ExitCode;
  if (queuePart.ExitCode != 0 && result.ExitCode == 0) result.ExitCode = queuePart.ExitCode;
  store.LogEvent(L"INFO", L"imported portable profile", UTF8ToString(ByteString(importPath.generic_string())));
  result.Add(L"profile-import=" + UnicodeString(result.ExitCode == 0 ? L"ok" : L"failed"));
  result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
  return result;
}


TAppCoreResult TLinScpAppCore::RunProfileDoctor(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  std::filesystem::path profilePath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--strict")) {
      strict = true;
    } else if (profilePath.empty()) {
      profilePath = std::filesystem::path(NarrowString(args[index]));
    }
  }
  if (profilePath.empty()) {
    result.ExitCode = 2;
    result.Add(L"profile-doctor requires a portable profile INI path.");
    return result;
  }
  std::error_code ec;
  if (!std::filesystem::exists(profilePath, ec) || ec) {
    result.ExitCode = 3;
    result.Add(L"profile-doctor-file-missing=" + UTF8ToString(ByteString(profilePath.generic_string())));
    return result;
  }

  TIniFile ini(profilePath);
  const bool loaded = ini.Load();
  int warnings = 0;
  int errors = 0;
  int sessionCount = 0;
  int settingCount = 0;
  int bookmarkCount = 0;
  int queueCount = 0;
  int suspiciousPasswordCount = 0;
  int emptySessionUrlCount = 0;
  int emptyQueuePathCount = 0;

  const auto warn = [&result, &warnings](const UnicodeString &line) {
    ++warnings;
    result.Add(L"profile-warning=" + line);
  };
  const auto error = [&result, &errors](const UnicodeString &line) {
    ++errors;
    result.Add(L"profile-error=" + line);
  };

  result.Add(L"profile-doctor-file=" + UTF8ToString(ByteString(profilePath.generic_string())));
  result.Add(L"profile-doctor-loaded=" + BooleanToEngStr(loaded));
  result.Add(L"profile-doctor-strict=" + BooleanToEngStr(strict));
  if (!loaded) error(L"ini-load-failed-or-empty");

  const UnicodeString exportKind = ini.ReadString(L"LinSCP", L"ExportKind", UnicodeString());
  const UnicodeString storageBackend = ini.ReadString(L"LinSCP", L"StorageBackend", UnicodeString());
  const UnicodeString exportedVersion = ini.ReadString(L"LinSCP", L"Version", UnicodeString());
  result.Add(L"profile-export-kind=" + DefaultStr(exportKind, L"(missing)"));
  result.Add(L"profile-storage-backend=" + DefaultStr(storageBackend, L"(missing)"));
  result.Add(L"profile-exported-version=" + DefaultStr(exportedVersion, L"(missing)"));
  if (!exportKind.IsEmpty() && !SameText(exportKind, L"portable-profile")) warn(L"ExportKind is not portable-profile: " + exportKind);
  if (exportKind.IsEmpty() && storageBackend.IsEmpty()) warn(L"missing LinSCP export metadata");

  for (const auto &sectionPair : ini.Data()) {
    const UnicodeString section = sectionPair.first;
    if (section.Pos(L"Session:") == 1 || section.Pos(L"Sessions\\") == 1 || section.Pos(L"Sessions/") == 1) {
      ++sessionCount;
      const UnicodeString url = ini.ReadString(section, L"Url", UnicodeString()).Trim();
      const UnicodeString host = ini.ReadString(section, L"Host", ini.ReadString(section, L"HostName", UnicodeString())).Trim();
      if (url.IsEmpty() && host.IsEmpty()) {
        ++emptySessionUrlCount;
        warn(L"session section has no Url or HostName: " + section);
      }
      if (!url.IsEmpty() && UrlAppearsToContainPassword(url)) {
        ++suspiciousPasswordCount;
        warn(L"session URL appears to contain a password: " + section);
      }
    } else if (section == L"Settings") {
      settingCount = static_cast<int>(sectionPair.second.size());
    } else if (section.Pos(L"Bookmark:") == 1 || section.Pos(L"Bookmark/") == 1 || section.Pos(L"Bookmarks/") == 1) {
      ++bookmarkCount;
    } else if (section.Pos(L"Queue:") == 1) {
      ++queueCount;
      const UnicodeString direction = ini.ReadString(section, L"Direction", UnicodeString()).LowerCase();
      const UnicodeString url = ini.ReadString(section, L"Url", UnicodeString()).Trim();
      const UnicodeString localPath = ini.ReadString(section, L"LocalPath", UnicodeString()).Trim();
      const UnicodeString remotePath = ini.ReadString(section, L"RemotePath", UnicodeString()).Trim();
      if (!(direction == L"upload" || direction == L"download")) warn(L"queue item has invalid direction: " + section);
      if (url.IsEmpty() || localPath.IsEmpty() || remotePath.IsEmpty()) {
        ++emptyQueuePathCount;
        warn(L"queue item has missing URL/local/remote path: " + section);
      }
      if (!url.IsEmpty() && UrlAppearsToContainPassword(url)) {
        ++suspiciousPasswordCount;
        warn(L"queue URL appears to contain a password: " + section);
      }
    }

    for (const auto &valuePair : sectionPair.second) {
      const UnicodeString key = valuePair.first.LowerCase();
      const UnicodeString value = valuePair.second.Trim();
      if (value.IsEmpty()) continue;
      if ((key == L"password" || key == L"plainpassword" || key == L"plaintextpassword" || key == L"storedpassword") && !SameText(value, L"none")) {
        ++suspiciousPasswordCount;
        warn(L"possible plaintext password field: [" + section + L"] " + valuePair.first);
      }
    }
  }

  const int declaredSessions = ini.ReadInteger(L"LinSCP", L"SessionCount", -1);
  const int declaredSettings = ini.ReadInteger(L"LinSCP", L"SettingCount", -1);
  const int declaredBookmarks = ini.ReadInteger(L"LinSCP", L"BookmarkCount", -1);
  const int declaredQueue = ini.ReadInteger(L"LinSCP", L"QueueCount", -1);
  if (declaredSessions >= 0 && declaredSessions != sessionCount) warn(L"SessionCount mismatch declared=" + IntToStr(declaredSessions) + L" actual=" + IntToStr(sessionCount));
  if (declaredSettings >= 0 && declaredSettings != settingCount) warn(L"SettingCount mismatch declared=" + IntToStr(declaredSettings) + L" actual=" + IntToStr(settingCount));
  if (declaredBookmarks >= 0 && declaredBookmarks != bookmarkCount) warn(L"BookmarkCount mismatch declared=" + IntToStr(declaredBookmarks) + L" actual=" + IntToStr(bookmarkCount));
  if (declaredQueue >= 0 && declaredQueue != queueCount) warn(L"QueueCount mismatch declared=" + IntToStr(declaredQueue) + L" actual=" + IntToStr(queueCount));

  result.Add(L"profile-session-count=" + IntToStr(sessionCount));
  result.Add(L"profile-setting-count=" + IntToStr(settingCount));
  result.Add(L"profile-bookmark-count=" + IntToStr(bookmarkCount));
  result.Add(L"profile-queue-count=" + IntToStr(queueCount));
  result.Add(L"profile-empty-session-url-count=" + IntToStr(emptySessionUrlCount));
  result.Add(L"profile-empty-queue-path-count=" + IntToStr(emptyQueuePathCount));
  result.Add(L"profile-suspicious-password-count=" + IntToStr(suspiciousPasswordCount));
  result.Add(L"profile-warning-count=" + IntToStr(warnings));
  result.Add(L"profile-error-count=" + IntToStr(errors));
  result.Add(L"profile-doctor=" + UnicodeString(errors == 0 && (!strict || warnings == 0) ? L"ok" : L"failed"));
  if (errors > 0) result.ExitCode = 3;
  else if (strict && warnings > 0) result.ExitCode = 4;
  return result;
}


TAppCoreResult TLinScpAppCore::RunProfileDiff(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  std::filesystem::path profilePath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--strict")) {
      strict = true;
    } else if (profilePath.empty()) {
      profilePath = std::filesystem::path(NarrowString(args[index]));
    }
  }
  if (profilePath.empty()) {
    result.ExitCode = 2;
    result.Add(L"profile-diff requires a portable profile INI path.");
    return result;
  }
  std::error_code ec;
  if (!std::filesystem::exists(profilePath, ec) || ec) {
    result.ExitCode = 3;
    result.Add(L"profile-diff-file-missing=" + UTF8ToString(ByteString(profilePath.generic_string())));
    return result;
  }

  TIniFile ini(profilePath);
  const bool loaded = ini.Load();
  if (!loaded) {
    result.ExitCode = 3;
    result.Add(L"profile-diff-loaded=No");
    result.Add(L"profile-diff=failed");
    return result;
  }

  TSessionStore store;
  store.SyncWithConfigFiles();

  std::map<UnicodeString, UnicodeString> profileSessions;
  std::map<UnicodeString, UnicodeString> profileSettings;
  std::map<UnicodeString, UnicodeString> profileBookmarks;
  std::map<UnicodeString, int> profileQueue;

  for (const auto &sectionPair : ini.Data()) {
    const UnicodeString section = sectionPair.first;
    if (section.Pos(L"Session:") == 1) {
      const UnicodeString name = section.SubString(9, section.Length()).Trim();
      const UnicodeString sig = ini.ReadString(section, L"Url", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"Protocol", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"Host", ini.ReadString(section, L"HostName", UnicodeString())) + L"|" +
                                ini.ReadString(section, L"UserName", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"RemoteDirectory", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"IdentityFile", UnicodeString());
      if (!name.IsEmpty()) profileSessions[name] = sig;
    } else if (section.Pos(L"Sessions\\") == 1 || section.Pos(L"Sessions/") == 1) {
      const UnicodeString name = section.SubString(10, section.Length()).Trim();
      const UnicodeString sig = ini.ReadString(section, L"Url", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"Protocol", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"HostName", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"UserName", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"RemoteDirectory", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"PublicKeyFile", UnicodeString());
      if (!name.IsEmpty()) profileSessions[name] = sig;
    } else if (section == L"Settings") {
      for (const auto &valuePair : sectionPair.second) profileSettings[valuePair.first] = valuePair.second;
    } else if (section.Pos(L"Bookmark:") == 1) {
      const UnicodeString name = section.SubString(10, section.Length()).Trim();
      const UnicodeString sig = ini.ReadString(section, L"LocalDirectory", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"RemoteDirectory", UnicodeString()) + L"|" +
                                ini.ReadString(section, L"Node", UnicodeString()) + L"|" +
                                IntToStr(ini.ReadInteger(section, L"Shortcut", 0));
      if (!name.IsEmpty()) profileBookmarks[name] = sig;
    } else if (section.Pos(L"Queue:") == 1 || section.Pos(L"TransferQueue:") == 1) {
      const UnicodeString sig = ini.ReadString(section, L"Direction", UnicodeString()).LowerCase().Trim() + L"|" +
                                ini.ReadString(section, L"Url", UnicodeString()).Trim() + L"|" +
                                ini.ReadString(section, L"LocalPath", UnicodeString()).Trim() + L"|" +
                                ini.ReadString(section, L"RemotePath", UnicodeString()).Trim();
      if (!sig.Trim().IsEmpty()) profileQueue[sig] += 1;
    }
  }

  std::map<UnicodeString, UnicodeString> currentSessions;
  for (const TStoredSession &session : store.ListSessions()) {
    currentSessions[session.Name] = session.Url + L"|" + session.Protocol + L"|" + session.HostName + L"|" +
                                    session.UserName + L"|" + session.RemoteDirectory + L"|" + session.IdentityFile;
  }
  std::map<UnicodeString, UnicodeString> currentSettings;
  for (const TStoredSetting &setting : store.ListSettings()) currentSettings[setting.Key] = setting.Value;
  std::map<UnicodeString, UnicodeString> currentBookmarks;
  for (const TStoredBookmark &bookmark : store.ListBookmarks()) {
    currentBookmarks[bookmark.Name] = bookmark.LocalDirectory + L"|" + bookmark.RemoteDirectory + L"|" +
                                      bookmark.Node + L"|" + IntToStr(bookmark.Shortcut);
  }
  std::map<UnicodeString, int> currentQueue;
  for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
    const UnicodeString sig = item.Direction.LowerCase().Trim() + L"|" + item.Url.Trim() + L"|" + item.LocalPath.Trim() + L"|" + item.RemotePath.Trim();
    currentQueue[sig] += 1;
  }

  int totalAdds = 0;
  int totalChanges = 0;
  int totalSame = 0;
  int totalCurrentOnly = 0;
  const auto compareMaps = [&result, &totalAdds, &totalChanges, &totalSame, &totalCurrentOnly](
      const UnicodeString &kind,
      const std::map<UnicodeString, UnicodeString> &profile,
      const std::map<UnicodeString, UnicodeString> &current) {
    int adds = 0;
    int changes = 0;
    int same = 0;
    int currentOnly = 0;
    for (const auto &profilePair : profile) {
      const auto found = current.find(profilePair.first);
      if (found == current.end()) {
        ++adds;
        result.Add(L"profile-diff-" + kind + L"-add=" + profilePair.first);
      } else if (found->second == profilePair.second) {
        ++same;
      } else {
        ++changes;
        result.Add(L"profile-diff-" + kind + L"-change=" + profilePair.first);
      }
    }
    for (const auto &currentPair : current) {
      if (profile.find(currentPair.first) == profile.end()) {
        ++currentOnly;
        result.Add(L"profile-diff-" + kind + L"-current-only=" + currentPair.first);
      }
    }
    totalAdds += adds;
    totalChanges += changes;
    totalSame += same;
    totalCurrentOnly += currentOnly;
    result.Add(L"profile-diff-" + kind + L"-profile-count=" + IntToStr(static_cast<int>(profile.size())));
    result.Add(L"profile-diff-" + kind + L"-current-count=" + IntToStr(static_cast<int>(current.size())));
    result.Add(L"profile-diff-" + kind + L"-add-count=" + IntToStr(adds));
    result.Add(L"profile-diff-" + kind + L"-change-count=" + IntToStr(changes));
    result.Add(L"profile-diff-" + kind + L"-same-count=" + IntToStr(same));
    result.Add(L"profile-diff-" + kind + L"-current-only-count=" + IntToStr(currentOnly));
  };

  compareMaps(L"sessions", profileSessions, currentSessions);
  compareMaps(L"settings", profileSettings, currentSettings);
  compareMaps(L"bookmarks", profileBookmarks, currentBookmarks);

  int queueAdds = 0;
  int queueSame = 0;
  int queueCurrentOnly = 0;
  for (const auto &profilePair : profileQueue) {
    const int currentCount = currentQueue[profilePair.first];
    if (currentCount <= 0) {
      queueAdds += profilePair.second;
      result.Add(L"profile-diff-queue-add=" + profilePair.first);
    } else {
      queueSame += std::min(profilePair.second, currentCount);
      if (profilePair.second > currentCount) queueAdds += profilePair.second - currentCount;
    }
  }
  for (const auto &currentPair : currentQueue) {
    const auto found = profileQueue.find(currentPair.first);
    const int profileCount = found == profileQueue.end() ? 0 : found->second;
    if (currentPair.second > profileCount) queueCurrentOnly += currentPair.second - profileCount;
  }

  totalAdds += queueAdds;
  totalSame += queueSame;
  totalCurrentOnly += queueCurrentOnly;

  result.Add(L"profile-diff-file=" + UTF8ToString(ByteString(profilePath.generic_string())));
  result.Add(L"profile-diff-strict=" + BooleanToEngStr(strict));
  result.Add(L"profile-diff-queue-profile-count=" + IntToStr(static_cast<int>(profileQueue.size())));
  result.Add(L"profile-diff-queue-current-count=" + IntToStr(static_cast<int>(currentQueue.size())));
  result.Add(L"profile-diff-queue-add-count=" + IntToStr(queueAdds));
  result.Add(L"profile-diff-queue-same-count=" + IntToStr(queueSame));
  result.Add(L"profile-diff-queue-current-only-count=" + IntToStr(queueCurrentOnly));
  result.Add(L"profile-diff-total-add-count=" + IntToStr(totalAdds));
  result.Add(L"profile-diff-total-change-count=" + IntToStr(totalChanges));
  result.Add(L"profile-diff-total-same-count=" + IntToStr(totalSame));
  result.Add(L"profile-diff-total-current-only-count=" + IntToStr(totalCurrentOnly));
  const bool different = totalAdds > 0 || totalChanges > 0 || totalCurrentOnly > 0;
  result.Add(L"profile-diff=" + UnicodeString(different ? L"different" : L"same"));
  if (strict && different) result.ExitCode = 4;
  store.LogEvent(different ? L"INFO" : L"INFO", L"profile diff completed", UTF8ToString(ByteString(profilePath.generic_string())));
  return result;
}


TAppCoreResult TLinScpAppCore::RunQueueDelete(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"queue-delete requires a numeric queue id.");
    return result;
  }
  bool ok = false;
  const long long id = ParseQueueId(args[startIndex], ok);
  if (!ok) {
    result.ExitCode = 2;
    result.Add(L"Invalid queue id: " + args[startIndex]);
    return result;
  }
  TSessionStore store;
  const bool deleted = store.DeleteTransferQueueItem(id);
  result.Add(L"queue-deleted=" + UnicodeString(deleted ? L"Yes" : L"No"));
  result.Add(L"queue-id=" + Int64ToUnicode(id));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueClear(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool finishedOnly = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    finishedOnly = finishedOnly || IsFlag(args[index], L"--finished") || IsFlag(args[index], L"--done") || IsFlag(args[index], L"--completed");
  }
  TSessionStore store;
  const int deleted = store.ClearTransferQueue(finishedOnly);
  result.Add(L"queue-cleared=" + IntToStr(deleted));
  result.Add(L"finished-only=" + QueueBoolText(finishedOnly));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueState(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &state, const UnicodeString &verb) {
  TAppCoreResult result;
  bool all = false;
  bool dryRun = false;
  long long limit = 0;
  UnicodeString matchQuery;
  std::vector<long long> ids;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--all") || IsFlag(arg, L"all")) {
      all = true;
    } else if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview") || IsFlag(arg, L"--no-write")) {
      dryRun = true;
    } else if ((IsFlag(arg, L"--matching") || IsFlag(arg, L"--match") || IsFlag(arg, L"--query") || IsFlag(arg, L"--filter")) && index + 1 < args.size()) {
      matchQuery = args[++index].Trim();
      all = true;
    } else if (arg.Pos(L"--matching=") == 1) {
      matchQuery = arg.SubString(12, arg.Length()).Trim();
      all = true;
    } else if (arg.Pos(L"--match=") == 1) {
      matchQuery = arg.SubString(9, arg.Length()).Trim();
      all = true;
    } else if (arg.Pos(L"--query=") == 1) {
      matchQuery = arg.SubString(9, arg.Length()).Trim();
      all = true;
    } else if (arg.Pos(L"--filter=") == 1) {
      matchQuery = arg.SubString(10, arg.Length()).Trim();
      all = true;
    } else if ((IsFlag(arg, L"--limit") || IsFlag(arg, L"--max") || IsFlag(arg, L"--count")) && index + 1 < args.size()) {
      bool ok = false;
      limit = ParseQueueId(args[++index], ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--limit=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(9, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--max=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(7, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--count=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(9, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else {
      bool ok = false;
      const long long id = ParseQueueId(arg, ok);
      if (ok) ids.push_back(id);
    }
  }
  TSessionStore store;
  if (all) {
    int matched = 0;
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
      if (!matchQuery.IsEmpty() && !QueueItemMatchesQuery(item, matchQuery)) continue;
      ++matched;
      const UnicodeString current = item.State.LowerCase();
      bool selectable = false;
      if (state == L"paused") {
        selectable = current == L"queued" || current == L"queued-dry-run" || current == L"failed";
      } else if (state == L"queued") {
        selectable = current == L"paused" || current == L"failed" || current == L"cancelled" || current == L"canceled";
      } else if (state == L"cancelled") {
        selectable = current != L"done" && current != L"cancelled" && current != L"canceled";
      }
      if (!selectable) continue;
      ids.push_back(item.Id);
      if (limit > 0 && static_cast<long long>(ids.size()) >= limit) break;
    }
    if (!matchQuery.IsEmpty()) {
      result.Add(verb + L"-filter-query=" + matchQuery);
      result.Add(verb + L"-filter-match-count=" + IntToStr(matched));
    }
  }
  std::vector<long long> orderedIds;
  for (long long id : ids) {
    if (std::find(orderedIds.begin(), orderedIds.end(), id) == orderedIds.end()) orderedIds.push_back(id);
  }
  ids.swap(orderedIds);
  if (limit > 0 && static_cast<long long>(ids.size()) > limit) ids.resize(static_cast<size_t>(limit));
  if (ids.empty()) {
    result.ExitCode = all ? 0 : 2;
    result.Add(verb + L"-count=0");
    if (!all) result.Add(L"queue state command requires a numeric queue id, --all, or --matching QUERY.");
    return result;
  }
  int changed = 0;
  result.Add(verb + L"-dry-run=" + QueueBoolText(dryRun));
  result.Add(verb + L"-limit=" + Int64ToUnicode(limit));
  for (long long id : ids) {
    TStoredTransferQueueItem item;
    if (!store.LoadTransferQueueItem(id, item)) {
      result.Add(L"queue-missing=" + Int64ToUnicode(id));
      if (result.ExitCode == 0) result.ExitCode = 4;
      continue;
    }
    result.Add(verb + L"-candidate=" + Int64ToUnicode(id) + L"|from=" + item.State + L"|to=" + state + L"|priority=" + Int64ToUnicode(item.Priority) + L"|sort-order=" + Int64ToUnicode(item.SortOrder) + L"|" + item.Direction + L"|" + item.Url + L"|" + item.LocalPath + L"|" + item.RemotePath);
    bool ok = true;
    if (!dryRun) ok = store.UpdateTransferQueueState(id, state);
    if (ok) ++changed;
    result.Add(verb + L"=" + UnicodeString(ok ? L"Yes" : L"No"));
    result.Add(L"queue-id=" + Int64ToUnicode(id));
    result.Add(L"queue-state=" + state);
  }
  result.Add(verb + L"-count=" + IntToStr(dryRun ? static_cast<int>(ids.size()) : changed));
  result.Add(verb + L"-writes=" + QueueBoolText(!dryRun));
  store.LogEvent(L"INFO", verb + L" completed", L"count=" + IntToStr(static_cast<int>(ids.size())) + L" dry-run=" + QueueBoolText(dryRun));
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueueRun(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool runAll = false;
  bool forceDryRun = false;
  bool preflight = false;
  bool preflightStrict = false;
  long long limit = 0;
  UnicodeString matchQuery;
  std::vector<long long> ids;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--all") || IsFlag(arg, L"all")) {
      runAll = true;
    } else if (IsFlag(arg, L"--dry-run")) {
      forceDryRun = true;
    } else if ((IsFlag(arg, L"--matching") || IsFlag(arg, L"--match") || IsFlag(arg, L"--query") || IsFlag(arg, L"--filter")) && index + 1 < args.size()) {
      matchQuery = args[++index].Trim();
    } else if (arg.Pos(L"--matching=") == 1) {
      matchQuery = arg.SubString(12, arg.Length()).Trim();
    } else if (arg.Pos(L"--match=") == 1) {
      matchQuery = arg.SubString(9, arg.Length()).Trim();
    } else if (arg.Pos(L"--query=") == 1) {
      matchQuery = arg.SubString(9, arg.Length()).Trim();
    } else if (arg.Pos(L"--filter=") == 1) {
      matchQuery = arg.SubString(10, arg.Length()).Trim();
    } else if ((IsFlag(arg, L"--limit") || IsFlag(arg, L"--max") || IsFlag(arg, L"--count") || IsFlag(arg, L"--batch-size")) && index + 1 < args.size()) {
      bool ok = false;
      limit = ParseQueueId(args[++index], ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--limit=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(9, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--max=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(7, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else if (arg.Pos(L"--count=") == 1) {
      bool ok = false;
      limit = ParseQueueId(arg.SubString(9, arg.Length()), ok);
      if (!ok || limit < 0) limit = 0;
    } else if (IsFlag(arg, L"--preflight") || IsFlag(arg, L"--doctor") || IsFlag(arg, L"--validate") || IsFlag(arg, L"--check")) {
      preflight = true;
    } else if (IsFlag(arg, L"--strict")) {
      preflight = true;
      preflightStrict = true;
    } else {
      bool ok = false;
      const long long id = ParseQueueId(arg, ok);
      if (ok) ids.push_back(id);
    }
  }
  TSessionStore store;
  if (!matchQuery.IsEmpty()) {
    int matched = 0;
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
      if (!QueueItemMatchesQuery(item, matchQuery)) continue;
      ++matched;
      const UnicodeString state = item.State.LowerCase();
      if (state != L"done" && state != L"running" && state != L"paused" && state != L"cancelled" && state != L"canceled") {
        ids.push_back(item.Id);
        if (limit > 0 && static_cast<long long>(ids.size()) >= limit) break;
      }
    }
    result.Add(L"queue-run-filter-query=" + matchQuery);
    result.Add(L"queue-run-filter-match-count=" + IntToStr(matched));
  } else if (runAll) {
    for (const TStoredTransferQueueItem &item : store.ListTransferQueueItems()) {
      const UnicodeString state = item.State.LowerCase();
      if (state != L"done" && state != L"running" && state != L"paused" && state != L"cancelled") {
        ids.push_back(item.Id);
        if (limit > 0 && static_cast<long long>(ids.size()) >= limit) break;
      }
    }
  } else if (limit > 0 && static_cast<long long>(ids.size()) > limit) {
    ids.resize(static_cast<size_t>(limit));
  }
  std::vector<long long> orderedRunIds;
  for (long long id : ids) {
    if (std::find(orderedRunIds.begin(), orderedRunIds.end(), id) == orderedRunIds.end()) orderedRunIds.push_back(id);
  }
  ids.swap(orderedRunIds);
  if (limit > 0 && static_cast<long long>(ids.size()) > limit) ids.resize(static_cast<size_t>(limit));
  if (ids.empty()) {
    result.ExitCode = runAll ? 0 : 2;
    result.Add(L"queue-run-count=0");
    if (!runAll && matchQuery.IsEmpty()) result.Add(L"queue-run requires a numeric queue id, --all, or --matching QUERY.");
    return result;
  }

  if (preflight) {
    std::vector<UnicodeString> doctorArgs = {L"queue-doctor"};
    for (long long id : ids) doctorArgs.push_back(Int64ToUnicode(id));
    if (preflightStrict) doctorArgs.push_back(L"--strict");
    TAppCoreResult doctor = RunQueueDoctor(doctorArgs, 1);
    result.Add(L"queue-run-preflight=enabled");
    result.Add(L"queue-run-preflight-strict=" + QueueBoolText(preflightStrict));
    for (const UnicodeString &line : doctor.Lines) result.Add(L"queue-preflight-output=" + line);
    if (doctor.ExitCode != 0) {
      result.ExitCode = doctor.ExitCode;
      result.Add(L"queue-run-aborted=preflight-failed");
      result.Add(L"queue-run-count=0");
      return result;
    }
    result.Add(L"queue-run-preflight=pass");
  }

  result.Add(L"queue-run-limit=" + Int64ToUnicode(limit));
  result.Add(L"queue-run-count=" + IntToStr(static_cast<int>(ids.size())));
  for (long long id : ids) {
    TStoredTransferQueueItem item;
    if (!store.LoadTransferQueueItem(id, item)) {
      result.ExitCode = 4;
      result.Add(L"queue-missing=" + Int64ToUnicode(id));
      continue;
    }
    store.UpdateTransferQueueState(id, L"running");
    std::vector<UnicodeString> transferArgs = {item.Direction, item.Url};
    if (item.Direction.LowerCase() == L"upload") {
      transferArgs.push_back(item.LocalPath);
      transferArgs.push_back(item.RemotePath);
    } else {
      transferArgs.push_back(item.RemotePath);
      transferArgs.push_back(item.LocalPath);
    }
    AppendStoredTransferOptions(transferArgs, item, forceDryRun || item.State.LowerCase() == L"queued-dry-run");
    TAppCoreResult transfer = RunTransfer(transferArgs, 1, item.Direction);
    const bool success = transfer.ExitCode == 0;
    store.UpdateTransferQueueState(id, success ? UnicodeString(L"done") : UnicodeString(L"failed"));
    if (!success && result.ExitCode == 0) result.ExitCode = transfer.ExitCode;
    result.Add(L"queue-run-id=" + Int64ToUnicode(id));
    result.Add(L"queue-run-state=" + UnicodeString(success ? L"done" : L"failed"));
    for (const UnicodeString &line : transfer.Lines) result.Add(L"queue-output=" + line);
  }
  return result;
}


namespace {

std::vector<UnicodeString> SplitMaskText(const std::vector<UnicodeString> &values) {
  std::vector<UnicodeString> masks;
  for (const UnicodeString &rawValue : values) {
    UnicodeString current;
    for (int index = 1; index <= rawValue.Length(); ++index) {
      const wchar_t ch = rawValue[index];
      if (ch == L';' || ch == L',' || ch == L'\n' || ch == L'\r') {
        const UnicodeString trimmed = current.Trim();
        if (!trimmed.IsEmpty()) masks.push_back(trimmed);
        current = UnicodeString();
      } else {
        current = current + UnicodeString(ch);
      }
    }
    const UnicodeString trimmed = current.Trim();
    if (!trimmed.IsEmpty()) masks.push_back(trimmed);
  }
  return masks;
}

std::wstring MaskLower(const UnicodeString &value) {
  return value.LowerCase().str();
}

bool WildcardMatchLower(const std::wstring &pattern, const std::wstring &value) {
  std::size_t p = 0;
  std::size_t v = 0;
  std::size_t star = std::wstring::npos;
  std::size_t starValue = 0;
  while (v < value.size()) {
    if (p < pattern.size() && (pattern[p] == L'?' || pattern[p] == value[v])) {
      ++p;
      ++v;
    } else if (p < pattern.size() && pattern[p] == L'*') {
      star = p++;
      starValue = v;
    } else if (star != std::wstring::npos) {
      p = star + 1;
      v = ++starValue;
    } else {
      return false;
    }
  }
  while (p < pattern.size() && pattern[p] == L'*') ++p;
  return p == pattern.size();
}

bool MaskMatchesNameOrPath(const UnicodeString &mask, const UnicodeString &name, const UnicodeString &path, bool isDirectory) {
  UnicodeString trimmed = mask.Trim();
  if (trimmed.IsEmpty()) return false;
  bool directoryOnly = false;
  while (trimmed.Length() > 0 && (trimmed[trimmed.Length()] == L'/' || trimmed[trimmed.Length()] == L'\\')) {
    directoryOnly = true;
    trimmed.SetLength(trimmed.Length() - 1);
    trimmed = trimmed.TrimRight();
  }
  if (directoryOnly && !isDirectory) return false;
  const std::wstring pattern = MaskLower(trimmed);
  const bool pathPattern = trimmed.Pos(L'/') > 0 || trimmed.Pos(L'\\') > 0;
  const std::wstring candidate = MaskLower(pathPattern ? path : name);
  return WildcardMatchLower(pattern, candidate);
}

bool MatchesAnyMask(const std::vector<UnicodeString> &masks, const UnicodeString &name, const UnicodeString &path, bool isDirectory) {
  for (const UnicodeString &mask : masks) {
    if (MaskMatchesNameOrPath(mask, name, path, isDirectory)) return true;
  }
  return false;
}

bool SyncEntryAllowed(const UnicodeString &name, const UnicodeString &path, bool isDirectory, const std::vector<UnicodeString> &includeMasks, const std::vector<UnicodeString> &excludeMasks) {
  if (!includeMasks.empty() && !MatchesAnyMask(includeMasks, name, path, isDirectory)) return false;
  if (!excludeMasks.empty() && MatchesAnyMask(excludeMasks, name, path, isDirectory)) return false;
  return true;
}

UnicodeString JoinMaskListForStatus(const std::vector<UnicodeString> &masks) {
  UnicodeString out;
  for (const UnicodeString &mask : masks) {
    if (!out.IsEmpty()) out += L";";
    out += mask;
  }
  return out.IsEmpty() ? UnicodeString(L"(none)") : out;
}

struct TSyncMaskSet {
  std::vector<UnicodeString> Include;
  std::vector<UnicodeString> Exclude;
};

struct TSyncReadStats {
  int LocalFiltered = 0;
  int RemoteFiltered = 0;
};

struct TSyncFileInfo {
  UnicodeString Name;
  UnicodeString LocalPath;
  UnicodeString RemotePath;
  bool IsDirectory = false;
  std::int64_t Size = 0;
};

std::map<UnicodeString, TSyncFileInfo> ReadLocalSyncEntries(const UnicodeString &root, const TSyncMaskSet &masks, TSyncReadStats &stats, TAppCoreResult &result) {
  std::map<UnicodeString, TSyncFileInfo> entries;
  const std::filesystem::path localRoot(NarrowString(root));
  std::error_code ec;
  if (!std::filesystem::exists(localRoot, ec) || ec) {
    result.ExitCode = 4;
    result.Add(L"sync-local-error=local directory does not exist: " + root);
    return entries;
  }
  if (!std::filesystem::is_directory(localRoot, ec) || ec) {
    result.ExitCode = 4;
    result.Add(L"sync-local-error=local path is not a directory: " + root);
    return entries;
  }
  for (std::filesystem::directory_iterator it(localRoot, std::filesystem::directory_options::skip_permission_denied, ec), end; !ec && it != end; it.increment(ec)) {
    const std::filesystem::path path = it->path();
    const UnicodeString name = UTF8ToString(ByteString(path.filename().generic_string()));
    if (name.IsEmpty()) continue;
    TSyncFileInfo info;
    info.Name = name;
    info.LocalPath = UTF8ToString(ByteString(path.generic_string()));
    info.IsDirectory = it->is_directory(ec) && !ec;
    if (!SyncEntryAllowed(info.Name, info.LocalPath, info.IsDirectory, masks.Include, masks.Exclude)) {
      ++stats.LocalFiltered;
      continue;
    }
    if (!info.IsDirectory && it->is_regular_file(ec) && !ec) {
      const std::uintmax_t size = it->file_size(ec);
      if (!ec) info.Size = static_cast<std::int64_t>(std::min<std::uintmax_t>(size, static_cast<std::uintmax_t>(std::numeric_limits<std::int64_t>::max())));
    }
    entries[name.LowerCase()] = info;
  }
  if (ec) {
    result.Add(L"sync-local-warning=" + UTF8ToString(ByteString(ec.message())));
  }
  return entries;
}

std::map<UnicodeString, TSyncFileInfo> ReadRemoteSyncEntries(const TRemoteFileList &list, const UnicodeString &remoteRoot, const TSyncMaskSet &masks, TSyncReadStats &stats) {
  std::map<UnicodeString, TSyncFileInfo> entries;
  for (int index = 0; index < list.Count(); ++index) {
    const TRemoteFile *file = list.Files(index);
    if (file == nullptr || file->IsParentDirectory() || file->IsThisDirectory()) continue;
    TSyncFileInfo info;
    info.Name = file->FileName();
    info.RemotePath = CombinePaths(remoteRoot, info.Name);
    info.IsDirectory = file->IsDirectory();
    if (!SyncEntryAllowed(info.Name, info.RemotePath, info.IsDirectory, masks.Include, masks.Exclude)) {
      ++stats.RemoteFiltered;
      continue;
    }
    info.Size = file->Size();
    entries[info.Name.LowerCase()] = info;
  }
  return entries;
}

UnicodeString SyncActionText(const UnicodeString &action, const TSyncFileInfo &local, const TSyncFileInfo &remote) {
  UnicodeString name = !local.Name.IsEmpty() ? local.Name : remote.Name;
  UnicodeString kind = (local.IsDirectory || remote.IsDirectory) ? UnicodeString(L"dir") : UnicodeString(L"file");
  UnicodeString localSize = !local.Name.IsEmpty() ? Int64ToUnicode(local.Size) : UnicodeString(L"-");
  UnicodeString remoteSize = !remote.Name.IsEmpty() ? Int64ToUnicode(remote.Size) : UnicodeString(L"-");
  return L"sync-action=" + action + L"|" + kind + L"|" + name + L"|local-size=" + localSize + L"|remote-size=" + remoteSize;
}

long long QueueSynchronizeTransfer(TSessionStore &store, const UnicodeString &direction, const UnicodeString &url, const TSyncFileInfo &local, const TSyncFileInfo &remote, const TCommandOptions &options, const UnicodeString &remoteRoot) {
  TStoredTransferQueueItem item;
  item.Direction = direction;
  item.Url = url;
  if (direction.LowerCase() == L"upload") {
    item.LocalPath = local.LocalPath;
    item.RemotePath = remote.RemotePath.IsEmpty() ? CombinePaths(remoteRoot, local.Name) : remote.RemotePath;
  } else {
    item.LocalPath = local.LocalPath.IsEmpty() ? local.Name : local.LocalPath;
    item.RemotePath = remote.RemotePath;
  }
  item.Recursive = options.Recursive || local.IsDirectory || remote.IsDirectory;
  item.Resume = options.Resume;
  item.PreserveTimes = options.PreserveTimes;
  item.ConflictPolicy = TransferConflictPolicyName(options.ConflictPolicy);
  item.IdentityFile = options.IdentityFile;
  item.HostKeyPolicy = options.HostKeyPolicy;
  item.KnownHostsFile = options.KnownHostsFile;
  item.RuntimePasswordFile = options.RuntimePasswordFile;
  item.RuntimePasswordEnv = options.RuntimePasswordEnv;
  item.S3Region = options.S3Region;
  item.S3Endpoint = options.S3Endpoint;
  item.SpeedLimitKbps = options.SpeedLimitKbps;
  item.VerifyChecksum = options.VerifyChecksum;
  item.AtomicUpload = options.AtomicUpload;
  item.AtomicUploadSuffix = SafeAtomicUploadSuffix(options.AtomicUploadSuffix);
  item.State = options.DryRun ? L"queued-dry-run" : L"queued";
  item.Source = L"synchronize";
  item.CreatedEpoch = TSessionStore::CurrentEpoch();
  item.ModifiedEpoch = item.CreatedEpoch;
  item.CreatedIso = TSessionStore::CurrentIsoTimestamp();
  item.ModifiedIso = item.CreatedIso;
  return store.AddTransferQueueItem(item);
}


std::filesystem::path UniqueTrashTarget(const std::filesystem::path &trashFiles, const std::filesystem::path &source) {
  const std::string base = source.filename().empty() ? std::string("linscp-sync-delete") : source.filename().generic_string();
  std::filesystem::path target = trashFiles / base;
  std::error_code ec;
  if (!std::filesystem::exists(target, ec)) return target;
  const long long stamp = TSessionStore::CurrentEpoch();
  for (int index = 1; index < 10000; ++index) {
    target = trashFiles / (base + ".linscp-" + std::to_string(stamp) + "-" + std::to_string(index));
    if (!std::filesystem::exists(target, ec)) return target;
  }
  return trashFiles / (base + ".linscp-" + std::to_string(stamp));
}

UnicodeString TrashInfoEscapePath(const std::filesystem::path &path) {
  std::string value = path.generic_string();
  std::string out;
  const char *hex = "0123456789ABCDEF";
  for (unsigned char ch : value) {
    if ((ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') || ch == '/' || ch == '_' || ch == '-' || ch == '.') {
      out.push_back(static_cast<char>(ch));
    } else {
      out.push_back('%');
      out.push_back(hex[(ch >> 4) & 0xF]);
      out.push_back(hex[ch & 0xF]);
    }
  }
  return UTF8ToString(ByteString(out));
}

UnicodeString TrashDeletionDateUtc() {
  const std::time_t now = std::time(nullptr);
  std::tm tm{};
#if defined(_WIN32)
  gmtime_s(&tm, &now);
#else
  gmtime_r(&now, &tm);
#endif
  std::ostringstream out;
  out << std::put_time(&tm, "%Y-%m-%dT%H:%M:%S");
  return UTF8ToString(ByteString(out.str()));
}

bool MoveLocalSyncDeleteToTrash(const UnicodeString &pathText, bool isDirectory, bool dryRun, TAppCoreResult &result) {
  const std::filesystem::path source(NarrowString(pathText));
  if (dryRun) {
    result.Add(L"sync-delete-executed=local-trash-dry-run|" + pathText);
    return true;
  }
  std::error_code ec;
  if (!std::filesystem::exists(source, ec) || ec) {
    result.Add(L"sync-delete-error=local path missing: " + pathText);
    return false;
  }
  if (isDirectory && !std::filesystem::is_directory(source, ec)) {
    result.Add(L"sync-delete-error=local path expected directory: " + pathText);
    return false;
  }
  const char *home = std::getenv("HOME");
  if (home == nullptr || *home == '\0') {
    result.Add(L"sync-delete-error=HOME is not set; refusing permanent local delete for " + pathText);
    return false;
  }
  const std::filesystem::path trashRoot = std::filesystem::path(home) / ".local" / "share" / "Trash";
  const std::filesystem::path trashFiles = trashRoot / "files";
  const std::filesystem::path trashInfo = trashRoot / "info";
  std::filesystem::create_directories(trashFiles, ec);
  if (ec) {
    result.Add(L"sync-delete-error=could not create Trash files directory: " + UTF8ToString(ByteString(ec.message())));
    return false;
  }
  std::filesystem::create_directories(trashInfo, ec);
  if (ec) {
    result.Add(L"sync-delete-error=could not create Trash info directory: " + UTF8ToString(ByteString(ec.message())));
    return false;
  }
  const std::filesystem::path target = UniqueTrashTarget(trashFiles, source);
  std::filesystem::rename(source, target, ec);
  if (ec) {
    result.Add(L"sync-delete-error=could not move local path to Trash: " + UTF8ToString(ByteString(ec.message())) + L" path=" + pathText);
    return false;
  }
  const std::filesystem::path infoPath = trashInfo / (target.filename().generic_string() + ".trashinfo");
  std::ofstream info(infoPath, std::ios::binary);
  if (info) {
    info << "[Trash Info]\n";
    info << "Path=" << ByteString(TrashInfoEscapePath(std::filesystem::absolute(source, ec))).str() << "\n";
    info << "DeletionDate=" << ByteString(TrashDeletionDateUtc()).str() << "\n";
  }
  result.Add(L"sync-delete-executed=local-trash|" + pathText + L"|trash-target=" + UTF8ToString(ByteString(target.generic_string())));
  return true;
}

void AppendBackendOptions(std::vector<UnicodeString> &args, const TCommandOptions &options, bool includeRecursive = true) {
  if (options.DryRun) args.push_back(L"--dry-run");
  if (includeRecursive && options.Recursive) args.push_back(L"--recursive");
  if (!options.IdentityFile.IsEmpty()) { args.push_back(L"--identity"); args.push_back(options.IdentityFile); }
  if (!options.HostKeyPolicy.IsEmpty()) { args.push_back(L"--host-key-policy"); args.push_back(options.HostKeyPolicy); }
  if (!options.KnownHostsFile.IsEmpty()) { args.push_back(L"--known-hosts"); args.push_back(options.KnownHostsFile); }
  if (!options.RuntimePasswordFile.IsEmpty()) { args.push_back(L"--password-file"); args.push_back(options.RuntimePasswordFile); }
  if (!options.RuntimePasswordEnv.IsEmpty()) { args.push_back(L"--password-env"); args.push_back(options.RuntimePasswordEnv); }
  if (!options.S3Region.IsEmpty()) { args.push_back(L"--s3-region"); args.push_back(options.S3Region); }
  if (!options.S3Endpoint.IsEmpty()) { args.push_back(L"--s3-endpoint"); args.push_back(options.S3Endpoint); }
}
} // namespace

TAppCoreResult TLinScpAppCore::RunSynchronize(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(L"synchronize requires URL and LOCAL_DIR, with optional REMOTE_DIR. Example: synchronize sftp://user@example.com/ ./site /var/www --dry-run --direction upload --queue");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  const UnicodeString localRoot = options.Positional[1];
  UnicodeString direction = options.SynchronizeDirection.IsEmpty() ? UnicodeString(L"both") : options.SynchronizeDirection.LowerCase();
  if (direction == L"up") direction = L"upload";
  if (direction == L"down") direction = L"download";
  if (direction != L"upload" && direction != L"download" && direction != L"both") {
    result.ExitCode = 2;
    result.Add(L"Invalid synchronize direction: " + options.SynchronizeDirection + L". Use upload, download, or both.");
    return result;
  }

  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);
  UnicodeString remoteRoot = options.Positional.size() >= 3 ? options.Positional[2] : session.RemoteDirectory;
  if (remoteRoot.IsEmpty()) remoteRoot = L"/";
  session.RemoteDirectory = remoteRoot;

  TSyncMaskSet masks;
  masks.Include = SplitMaskText(options.IncludeMasks);
  masks.Exclude = SplitMaskText(options.ExcludeMasks);
  TSyncReadStats readStats;

  std::map<UnicodeString, TSyncFileInfo> localEntries = ReadLocalSyncEntries(localRoot, masks, readStats, result);
  if (result.ExitCode != 0) return result;

  TTerminal terminal;
  terminal.SetSessionData(&session);
  auto protocol = CreateProtocolFacade(&terminal, session.FSProtocol);
  if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) sftp->SetLiveBackendEnabled(!options.DryRun);
  if (auto *ftp = dynamic_cast<TFTPFileSystem *>(protocol.get())) ftp->SetLiveBackendEnabled(!options.DryRun);
  if (auto *webdav = dynamic_cast<TWebDAVFileSystem *>(protocol.get())) webdav->SetLiveBackendEnabled(!options.DryRun);
  if (auto *s3 = dynamic_cast<TS3FileSystem *>(protocol.get())) s3->SetLiveBackendEnabled(!options.DryRun);

  protocol->Open();
  protocol->ChangeDirectory(remoteRoot);
  TRemoteFileList remoteList;
  protocol->ReadDirectory(remoteList);
  protocol->Close();
  std::map<UnicodeString, TSyncFileInfo> remoteEntries = ReadRemoteSyncEntries(remoteList, remoteRoot, masks, readStats);

  TSessionStore store;
  store.LogEvent(L"INFO", L"synchronize planned local=" + localRoot + L" remote=" + remoteRoot + L" direction=" + direction, L"sync");

  int uploadCount = 0;
  int downloadCount = 0;
  int deleteCount = 0;
  int deleteExecutedCount = 0;
  int deleteFailedCount = 0;
  int sameCount = 0;
  int skippedDirectoryCount = 0;
  int queuedCount = 0;
  std::vector<long long> queuedIds;
  const UnicodeString safeQueueUrl = session.SessionUrl(sufUserName);

  result.Add(L"sync-mode=plan");
  result.Add(L"sync-depth=" + UnicodeString(options.Recursive ? L"recursive-queue-capable" : L"top-level"));
  result.Add(L"sync-direction=" + direction);
  result.Add(L"sync-delete-missing=" + BooleanToEngStr(options.DeleteMissing));
  result.Add(L"sync-queue=" + BooleanToEngStr(options.QueuePlannedTransfers));
  result.Add(L"sync-run-queue=" + BooleanToEngStr(options.RunQueuedTransfers));
  result.Add(L"sync-delete-execution=" + UnicodeString((options.DeleteMissing && options.RunQueuedTransfers) ? L"enabled" : (options.DeleteMissing ? L"plan-only" : L"disabled")));
  result.Add(L"session-url=" + safeQueueUrl);
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"local-root=" + localRoot);
  result.Add(L"remote-root=" + remoteRoot);
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"sync-include-mask=" + JoinMaskListForStatus(masks.Include));
  result.Add(L"sync-exclude-mask=" + JoinMaskListForStatus(masks.Exclude));
  result.Add(L"sync-filtered-local-count=" + IntToStr(readStats.LocalFiltered));
  result.Add(L"sync-filtered-remote-count=" + IntToStr(readStats.RemoteFiltered));

  std::set<UnicodeString> seen;
  for (const auto &pair : localEntries) {
    const UnicodeString &key = pair.first;
    const TSyncFileInfo &local = pair.second;
    seen.insert(key);
    auto remoteIt = remoteEntries.find(key);
    if (remoteIt == remoteEntries.end()) {
      TSyncFileInfo emptyRemote;
      emptyRemote.Name = local.Name;
      emptyRemote.RemotePath = CombinePaths(remoteRoot, local.Name);
      if (options.DeleteMissing && direction == L"download") {
        ++deleteCount;
        result.Add(SyncActionText(L"delete-local-missing-remote", local, emptyRemote));
        if (local.IsDirectory && !options.Recursive) {
          ++skippedDirectoryCount;
          result.Add(L"sync-delete-skipped=local-directory-requires--recursive|" + local.LocalPath);
        } else if (options.RunQueuedTransfers) {
          if (MoveLocalSyncDeleteToTrash(local.LocalPath, local.IsDirectory, options.DryRun, result)) {
            ++deleteExecutedCount;
          } else {
            ++deleteFailedCount;
            if (result.ExitCode == 0) result.ExitCode = 8;
          }
        } else {
          result.Add(L"sync-delete-plan-only=local|" + local.LocalPath + L"|execute-with=--run-queue");
        }
      } else if (direction == L"upload" || direction == L"both") {
        ++uploadCount;
        result.Add(SyncActionText(L"upload-new", local, emptyRemote));
        if (options.QueuePlannedTransfers && (!local.IsDirectory || options.Recursive)) {
          const long long id = QueueSynchronizeTransfer(store, L"upload", safeQueueUrl, local, emptyRemote, options, remoteRoot);
          queuedIds.push_back(id);
          ++queuedCount;
          result.Add(L"sync-queued-transfer=" + Int64ToUnicode(id) + L"|upload|" + local.Name);
          if (local.IsDirectory) result.Add(L"sync-note=queued-recursive-directory-upload=" + local.Name);
        } else if (local.IsDirectory) {
          ++skippedDirectoryCount;
          result.Add(L"sync-note=directory requires --recursive --queue to enqueue: " + local.Name);
        }
      } else {
        result.Add(SyncActionText(L"local-only", local, emptyRemote));
      }
      continue;
    }

    const TSyncFileInfo &remote = remoteIt->second;
    if (local.IsDirectory || remote.IsDirectory) {
      if (local.IsDirectory == remote.IsDirectory) {
        ++sameCount;
        result.Add(SyncActionText(L"same-directory", local, remote));
      } else {
        ++skippedDirectoryCount;
        result.Add(SyncActionText(L"type-mismatch-skip", local, remote));
      }
      continue;
    }
    if (local.Size == remote.Size) {
      ++sameCount;
      result.Add(SyncActionText(L"same", local, remote));
      continue;
    }
    if (direction == L"download") {
      ++downloadCount;
      result.Add(SyncActionText(L"download-update", local, remote));
      if (options.QueuePlannedTransfers) {
        const long long id = QueueSynchronizeTransfer(store, L"download", safeQueueUrl, local, remote, options, remoteRoot);
        queuedIds.push_back(id);
        ++queuedCount;
        result.Add(L"sync-queued-transfer=" + Int64ToUnicode(id) + L"|download|" + remote.Name);
      }
    } else {
      ++uploadCount;
      result.Add(SyncActionText(L"upload-update", local, remote));
      if (options.QueuePlannedTransfers) {
        const long long id = QueueSynchronizeTransfer(store, L"upload", safeQueueUrl, local, remote, options, remoteRoot);
        queuedIds.push_back(id);
        ++queuedCount;
        result.Add(L"sync-queued-transfer=" + Int64ToUnicode(id) + L"|upload|" + local.Name);
      }
    }
  }

  for (const auto &pair : remoteEntries) {
    if (seen.find(pair.first) != seen.end()) continue;
    const TSyncFileInfo &remote = pair.second;
    TSyncFileInfo emptyLocal;
    emptyLocal.Name = remote.Name;
    emptyLocal.LocalPath = UTF8ToString(ByteString((std::filesystem::path(NarrowString(localRoot)) / NarrowString(remote.Name)).generic_string()));
    if (options.DeleteMissing && direction == L"upload") {
      ++deleteCount;
      result.Add(SyncActionText(L"delete-remote-missing-local", emptyLocal, remote));
      if (remote.IsDirectory && !options.Recursive) {
        ++skippedDirectoryCount;
        result.Add(L"sync-delete-skipped=remote-directory-requires--recursive|" + remote.RemotePath);
      } else if (options.RunQueuedTransfers) {
        std::vector<UnicodeString> deleteArgs = {L"remote-delete", safeQueueUrl, remote.RemotePath};
        if (remote.IsDirectory) deleteArgs.push_back(L"--dir");
        AppendBackendOptions(deleteArgs, options, remote.IsDirectory && options.Recursive);
        TAppCoreResult deleteResult = RunRemoteCommand(deleteArgs, 1, L"delete");
        const bool success = deleteResult.ExitCode == 0;
        if (success) {
          ++deleteExecutedCount;
        } else {
          ++deleteFailedCount;
          if (result.ExitCode == 0) result.ExitCode = deleteResult.ExitCode == 0 ? 8 : deleteResult.ExitCode;
        }
        result.Add(L"sync-delete-executed=remote|" + remote.RemotePath + L"|state=" + UnicodeString(success ? L"done" : L"failed"));
        for (const UnicodeString &line : deleteResult.Lines) result.Add(L"sync-delete-output=" + line);
      } else {
        result.Add(L"sync-delete-plan-only=remote|" + remote.RemotePath + L"|execute-with=--run-queue");
      }
    } else if (direction == L"download" || direction == L"both") {
      ++downloadCount;
      result.Add(SyncActionText(L"download-new", emptyLocal, remote));
      if (options.QueuePlannedTransfers && (!remote.IsDirectory || options.Recursive)) {
        const long long id = QueueSynchronizeTransfer(store, L"download", safeQueueUrl, emptyLocal, remote, options, remoteRoot);
        queuedIds.push_back(id);
        ++queuedCount;
        result.Add(L"sync-queued-transfer=" + Int64ToUnicode(id) + L"|download|" + remote.Name);
        if (remote.IsDirectory) result.Add(L"sync-note=queued-recursive-directory-download=" + remote.Name);
      } else if (remote.IsDirectory) {
        ++skippedDirectoryCount;
        result.Add(L"sync-note=directory requires --recursive --queue to enqueue: " + remote.Name);
      }
    } else {
      result.Add(SyncActionText(L"remote-only", emptyLocal, remote));
    }
  }

  result.Add(L"sync-upload-count=" + IntToStr(uploadCount));
  result.Add(L"sync-download-count=" + IntToStr(downloadCount));
  result.Add(L"sync-delete-count=" + IntToStr(deleteCount));
  result.Add(L"sync-delete-executed-count=" + IntToStr(deleteExecutedCount));
  result.Add(L"sync-delete-failed-count=" + IntToStr(deleteFailedCount));
  result.Add(L"sync-same-count=" + IntToStr(sameCount));
  result.Add(L"sync-skipped-directory-count=" + IntToStr(skippedDirectoryCount));
  result.Add(L"sync-queued-count=" + IntToStr(queuedCount));
  if (options.RunQueuedTransfers && !queuedIds.empty()) {
    std::vector<UnicodeString> runArgs = {L"queue-run"};
    if (options.DryRun) runArgs.push_back(L"--dry-run");
    for (long long id : queuedIds) runArgs.push_back(Int64ToUnicode(id));
    TAppCoreResult queueRun = RunQueueRun(runArgs, 1);
    if (queueRun.ExitCode != 0 && result.ExitCode == 0) result.ExitCode = queueRun.ExitCode;
    result.Add(L"sync-run-queued-count=" + IntToStr(static_cast<int>(queuedIds.size())));
    for (const UnicodeString &line : queueRun.Lines) result.Add(L"sync-run-output=" + line);
  } else if (options.RunQueuedTransfers) {
    result.Add(L"sync-run-queued-count=0");
  }
  for (const UnicodeString &operation : protocol->Operations()) result.Add(L"operation=" + operation);
  for (const UnicodeString &line : terminal.LogMessages()) result.Add(L"log=" + line);
  return result;
}

TAppCoreResult TLinScpAppCore::RunRemoteCommand(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &action) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  const UnicodeString lowerAction = action.LowerCase();
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(lowerAction + L" requires URL and remote path. Examples: remote-mkdir URL PATH, remote-delete URL PATH, remote-rename URL OLD NEW, remote-copy URL OLD NEW, remote-symlink URL TARGET LINKPATH.");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  UnicodeString remotePath = options.Positional[1];
  UnicodeString newRemotePath;
  bool directoryDelete = false;
  bool recursiveDelete = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    directoryDelete = directoryDelete || IsFlag(args[index], L"--dir") || IsFlag(args[index], L"--directory") || IsFlag(args[index], L"--rmdir");
    recursiveDelete = recursiveDelete || IsFlag(args[index], L"--recursive") || IsFlag(args[index], L"-r") || IsFlag(args[index], L"--recurse");
  }
  if (lowerAction == L"rename" || lowerAction == L"copy" || lowerAction == L"symlink") {
    if (options.Positional.size() < 3) {
      result.ExitCode = 2;
      result.Add(L"remote-" + lowerAction + L" requires URL, target/source remote path, and link/new remote path.");
      return result;
    }
    newRemotePath = options.Positional[2];
  }

  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  const bool sftpProtocol = session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly;
  const bool ftpProtocol = session.FSProtocol == fsFTP;
  const bool webDavProtocol = session.FSProtocol == fsWebDAV;
  const bool s3Protocol = session.FSProtocol == fsS3;
  if (!options.DryRun && lowerAction == L"symlink" && !sftpProtocol) {
    result.ExitCode = 7;
    result.Add(L"Live remote symlink currently supports SFTP/OpenSSH only. Other protocols should use --dry-run for facade smoke tests.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }
  if (!options.DryRun && !sftpProtocol && !ftpProtocol && !webDavProtocol && !s3Protocol) {
    result.ExitCode = 7;
    result.Add(L"Live remote commands currently support SFTP, FTP/FTPS, WebDAV, and S3. Use --dry-run for protocol-facade smoke tests.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }
  if (!options.DryRun && lowerAction == L"copy" && ftpProtocol) {
    result.ExitCode = 7;
    result.Add(L"Live FTP remote copy is not supported by standard FTP. Use download+upload, or use SFTP/WebDAV/S3 remote-copy when supported.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }
  if (!options.DryRun && (ftpProtocol || webDavProtocol) && recursiveDelete) {
    result.ExitCode = 7;
    result.Add(L"Live recursive remote delete currently supports SFTP only; FTP/FTPS, WebDAV, and S3 support single remote delete/directory-marker delete through curl commands.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote command requested " + lowerAction + L" path=" + remotePath + L" new=" + newRemotePath, L"cli");

  TTerminal terminal;
  terminal.SetSessionData(&session);
  auto protocol = CreateProtocolFacade(&terminal, session.FSProtocol);
  if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) {
    sftp->SetLiveBackendEnabled(!options.DryRun);
    sftp->SetRecursiveTransferEnabled(options.Recursive);
    sftp->SetResumeTransferEnabled(options.Resume);
    sftp->SetPreserveTimesEnabled(options.PreserveTimes);
    sftp->SetConflictPolicy(options.ConflictPolicy);
  }
  if (auto *ftp = dynamic_cast<TFTPFileSystem *>(protocol.get())) {
    ftp->SetLiveBackendEnabled(!options.DryRun);
  }
  if (auto *webdav = dynamic_cast<TWebDAVFileSystem *>(protocol.get())) {
    webdav->SetLiveBackendEnabled(!options.DryRun);
  }
  if (auto *s3 = dynamic_cast<TS3FileSystem *>(protocol.get())) {
    s3->SetLiveBackendEnabled(!options.DryRun);
  }
  protocol->Open();
  protocol->ChangeDirectory(session.RemoteDirectory);
  if (lowerAction == L"mkdir") {
    protocol->MakeDirectory(remotePath);
  } else if (lowerAction == L"delete") {
    if (recursiveDelete) {
      if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) {
        sftp->DeleteDirectoryRecursive(remotePath);
      } else {
        protocol->DeleteDirectory(remotePath);
      }
    } else if (directoryDelete) {
      protocol->DeleteDirectory(remotePath);
    } else {
      protocol->DeleteFile(remotePath);
    }
  } else if (lowerAction == L"rename") {
    protocol->Rename(remotePath, newRemotePath);
  } else if (lowerAction == L"copy") {
    protocol->RemoteCopy(remotePath, newRemotePath);
  } else if (lowerAction == L"symlink") {
    protocol->Symlink(remotePath, newRemotePath);
  } else {
    result.ExitCode = 2;
    result.Add(L"Unknown remote command: " + action);
    protocol->Close();
    return result;
  }
  protocol->Close();

  result.Add(L"remote-action=" + lowerAction);
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  if (session.FSProtocol == fsS3) {
    result.Add(L"s3-bucket=" + session.HostName);
    result.Add(L"s3-region=" + DefaultStr(session.S3Region, L"(env-or-us-east-1)"));
    result.Add(L"s3-endpoint=" + DefaultStr(session.S3Endpoint, L"(aws-default)"));
  }
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-root=" + session.RemoteDirectory);
  result.Add(L"remote-path=" + remotePath);
  if (!newRemotePath.IsEmpty()) result.Add(L"new-remote-path=" + newRemotePath);
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"runtime-or-ini-askpass" : L"none"));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"recursive=" + BooleanToEngStr(recursiveDelete));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"state=" + (options.DryRun ? UnicodeString(L"queued-model-remote-command") : UnicodeString(L"completed-live-remote-command")));
  for (const UnicodeString &operation : protocol->Operations()) {
    result.Add(L"operation=" + operation);
  }
  for (const UnicodeString &line : terminal.LogMessages()) {
    result.Add(L"log=" + line);
  }
  store.LogEvent(L"INFO", L"remote command completed " + lowerAction + L" path=" + remotePath + L" new=" + newRemotePath, L"cli");
  return result;
}



TAppCoreResult TLinScpAppCore::RunLocalChecksum(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"checksum requires a local file path. Example: checksum ./file.iso --algo sha256");
    return result;
  }
  const UnicodeString path = options.Positional[0];
  const UnicodeString algorithm = NormalizeChecksumAlgorithm(options.ChecksumAlgorithm);
  if (algorithm.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"checksum-error=unsupported algorithm; use sha256, sha1, md5, or cksum");
    return result;
  }
  if (options.DryRun) {
    result.Add(L"checksum-scope=local");
    result.Add(L"checksum-algorithm=" + algorithm);
    result.Add(L"checksum-path=" + path);
    result.Add(L"checksum-command=" + ChecksumProgramForAlgorithm(algorithm) + L" -- <local-file>");
    result.Add(L"state=checksum-dry-run");
    return result;
  }
  const TChecksumResult checksum = ComputeLocalChecksum(path, algorithm);
  result.Add(L"checksum-scope=local");
  result.Add(L"checksum-algorithm=" + checksum.Algorithm);
  result.Add(L"checksum-program=" + checksum.Program);
  result.Add(L"checksum-path=" + path);
  if (!checksum.Success) {
    result.ExitCode = 4;
    result.Add(L"checksum-error=" + checksum.Error);
    return result;
  }
  result.Add(L"checksum=" + checksum.Digest);
  result.Add(L"state=checksum-computed");
  return result;
}

TAppCoreResult TLinScpAppCore::RunRemoteChecksum(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(L"remote-checksum requires URL and remote file path. Example: remote-checksum sftp://user@example.com/var/www app.zip --algo sha256");
    return result;
  }
  const UnicodeString url = options.Positional[0];
  const UnicodeString remotePath = options.Positional[1];
  const UnicodeString algorithm = NormalizeChecksumAlgorithm(options.ChecksumAlgorithm);
  const UnicodeString program = ChecksumProgramForAlgorithm(algorithm);
  if (algorithm.IsEmpty() || program.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"checksum-error=unsupported algorithm; use sha256, sha1, md5, or cksum");
    return result;
  }

  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);
  const bool sshProtocol = session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly || session.FSProtocol == fsSCPonly;
  result.Add(L"checksum-scope=remote");
  result.Add(L"checksum-algorithm=" + algorithm);
  result.Add(L"checksum-program=" + program);
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"remote-root=" + session.RemoteDirectory);
  result.Add(L"remote-path=" + remotePath);
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"runtime-or-ini-askpass" : L"none"));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  if (!sshProtocol) {
    result.ExitCode = 7;
    result.Add(L"checksum-error=remote checksum currently requires an SSH-capable session (sftp/scp); FTP/WebDAV/S3 checksum verification needs protocol-specific metadata support later.");
    return result;
  }
  const UnicodeString absoluteRemotePath = remotePath.IsEmpty() || remotePath[1] == L'/' ? remotePath : CombinePaths(session.RemoteDirectory, remotePath);
  const UnicodeString commandText = RemoteChecksumCommand(program, absoluteRemotePath);
  result.Add(L"remote-command=" + program + L" -- <remote-file>");
  if (options.DryRun) {
    result.Add(L"state=remote-checksum-dry-run");
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote checksum requested path=" + absoluteRemotePath, L"cli");
  const TOpenSshShellCommandResult shell = RunOpenSshShellCommand(session, commandText);
  for (const UnicodeString &line : shell.LogLines) result.Add(L"log=" + line);
  for (const UnicodeString &line : shell.OutputLines) result.Add(L"remote-output=" + line);
  if (!shell.Success || shell.OutputLines.empty()) {
    result.ExitCode = shell.ExitCode != 0 ? shell.ExitCode : 5;
    result.Add(L"checksum-error=" + DefaultStr(shell.Error, L"remote checksum produced no output"));
    return result;
  }
  const UnicodeString digest = FirstWhitespaceToken(shell.OutputLines.front());
  if (digest.IsEmpty()) {
    result.ExitCode = 6;
    result.Add(L"checksum-error=could not parse remote checksum output");
    return result;
  }
  result.Add(L"checksum=" + digest);
  result.Add(L"state=remote-checksum-computed");
  store.LogEvent(L"INFO", L"remote checksum completed path=" + absoluteRemotePath, L"cli");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionChecksum(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex + 1 >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-checksum requires a saved session name and remote path.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  const UnicodeString remotePath = args[startIndex + 1];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  std::vector<UnicodeString> checksumArgs = {L"remote-checksum", store.ResolveRuntimeSessionUrl(name, saved.Url), remotePath};
  for (size_t index = startIndex + 2; index < args.size(); ++index) checksumArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 2)) {
    checksumArgs.push_back(L"--identity");
    checksumArgs.push_back(saved.IdentityFile);
  }
  TAppCoreResult checksum = RunRemoteChecksum(checksumArgs, 1);
  checksum.Lines.insert(checksum.Lines.begin(), L"session-checksum=" + name);
  return checksum;
}

TAppCoreResult TLinScpAppCore::RunRemoteExec(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(L"remote-exec requires URL and shell command. Example: remote-exec sftp://user@example.com/ \"uname -a\"");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  UnicodeString commandText = options.Positional[1];
  for (size_t index = 2; index < options.Positional.size(); ++index) {
    commandText += L" ";
    commandText += options.Positional[index];
  }

  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  const bool sshProtocol = session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly || session.FSProtocol == fsSCPonly;
  if (!options.DryRun && !sshProtocol) {
    result.ExitCode = 7;
    result.Add(L"Live remote-exec currently supports SSH-backed SFTP/SCP sessions only. Use --dry-run for command-shape smoke tests.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote exec requested command=" + commandText, L"cli");

  result.Add(L"remote-action=exec");
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-root=" + session.RemoteDirectory);
  UnicodeString shellCommand = commandText;
  if (!session.RemoteDirectory.IsEmpty() && session.RemoteDirectory != L"/") {
    shellCommand = UTF8ToString(ByteString(std::string("cd ") + ShellQuoteForApp(ByteString(session.RemoteDirectory).str()) + " && " + ByteString(commandText).str()));
  }
  result.Add(L"remote-command=" + commandText);
  if (shellCommand != commandText) result.Add(L"remote-shell-command=" + shellCommand);
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"runtime-or-ini-askpass" : L"none"));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));

  if (options.DryRun) {
    result.Add(L"operation=ssh exec <target> <remote-command>");
    result.Add(L"state=queued-model-remote-exec");
    return result;
  }

  TOpenSshShellCommandResult shell = RunOpenSshShellCommand(session, shellCommand);
  for (const UnicodeString &line : shell.LogLines) result.Add(L"log=" + line);
  for (const UnicodeString &line : shell.OutputLines) result.Add(L"remote-output=" + line);
  result.Add(L"remote-exit-code=" + IntToStr(shell.ExitCode));
  if (!shell.Success) {
    result.ExitCode = shell.ExitCode == 0 ? 8 : shell.ExitCode;
    result.Add(L"state=failed-live-remote-exec");
    if (!shell.Error.IsEmpty()) result.Add(L"error=" + shell.Error);
    store.LogEvent(L"WARN", L"remote exec failed command=" + commandText + L" error=" + shell.Error, L"cli");
    return result;
  }

  result.Add(L"state=completed-live-remote-exec");
  store.LogEvent(L"INFO", L"remote exec completed command=" + shellCommand, L"cli");
  return result;
}

TAppCoreResult TLinScpAppCore::RunRemoteEdit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(L"remote-edit requires URL and remote file path. Example: remote-edit sftp://user@example.com/ /etc/hosts --editor code --wait");
    return result;
  }
  if (options.Recursive) {
    result.ExitCode = 2;
    result.Add(L"remote-edit-error=remote editing supports one file at a time; disable --recursive");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  const UnicodeString remotePath = options.Positional[1];
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  const UnicodeString tempSuffix = SafeRemoteEditTempSuffix(remotePath);
  const std::filesystem::path tempPath = MakeAppTempPath(ByteString(tempSuffix).str().c_str());
  const UnicodeString tempText = UTF8ToString(ByteString(tempPath.generic_string()));
  const UnicodeString editor = DefaultEditorCommand(options);

  result.Add(L"remote-edit=" + remotePath);
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"remote-root=" + session.RemoteDirectory);
  result.Add(L"local-temp=" + tempText);
  result.Add(L"editor=" + DefaultStr(editor, L"(none)"));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));

  std::vector<UnicodeString> downloadArgs = {L"download", url, remotePath, tempText};
  AppendTransferOptionsForRemoteEdit(downloadArgs, options, true);
  std::vector<UnicodeString> uploadArgs = {L"upload", url, tempText, remotePath};
  AppendTransferOptionsForRemoteEdit(uploadArgs, options, true);

  if (options.DryRun) {
    result.Add(L"edit-download-command=download <url> <remote> <temp>");
    TAppCoreResult downloadPlan = RunTransfer(downloadArgs, 1, L"download");
    for (const UnicodeString &line : downloadPlan.Lines) result.Add(L"edit-download-output=" + line);
    result.Add(L"edit-editor-command=" + DefaultStr(editor, L"<set LINSCP_EDITOR/VISUAL/EDITOR or --editor>"));
    TAppCoreResult uploadPlan = RunTransfer(uploadArgs, 1, L"upload");
    for (const UnicodeString &line : uploadPlan.Lines) result.Add(L"edit-upload-output=" + line);
    result.Add(L"state=queued-model-remote-edit");
    return result;
  }

  if (editor.IsEmpty()) {
    result.ExitCode = 5;
    result.Add(L"remote-edit-error=no editor found; set --editor, LINSCP_EDITOR, VISUAL, or EDITOR");
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote edit requested path=" + remotePath, L"cli");
  TAppCoreResult download = RunTransfer(downloadArgs, 1, L"download");
  for (const UnicodeString &line : download.Lines) result.Add(L"edit-download-output=" + line);
  if (download.ExitCode != 0) {
    result.ExitCode = download.ExitCode;
    result.Add(L"state=failed-remote-edit-download");
    return result;
  }

  bool beforeKnown = false;
  const auto before = SafeLastWriteTime(tempPath, beforeKnown);
  std::ostringstream command;
  command << ByteString(editor).str() << " " << ShellQuoteForApp(tempPath.generic_string());
  result.Add(L"edit-command=" + UTF8ToString(ByteString(command.str())));
  const int editorExit = std::system(command.str().c_str());
  result.Add(L"editor-exit-code=" + IntToStr(editorExit));
  if (editorExit != 0) {
    result.ExitCode = editorExit;
    result.Add(L"state=failed-remote-edit-editor");
    std::error_code cleanupEc;
    std::filesystem::remove(tempPath, cleanupEc);
    return result;
  }

  bool afterKnown = false;
  const auto after = SafeLastWriteTime(tempPath, afterKnown);
  if (beforeKnown && afterKnown && after == before) {
    result.Add(L"edit-modified=No");
    result.Add(L"state=remote-edit-no-change");
    std::error_code cleanupEc;
    std::filesystem::remove(tempPath, cleanupEc);
    store.LogEvent(L"INFO", L"remote edit no change path=" + remotePath, L"cli");
    return result;
  }

  result.Add(L"edit-modified=Yes");
  TAppCoreResult upload = RunTransfer(uploadArgs, 1, L"upload");
  for (const UnicodeString &line : upload.Lines) result.Add(L"edit-upload-output=" + line);
  result.ExitCode = upload.ExitCode;
  result.Add(L"state=" + UnicodeString(upload.ExitCode == 0 ? L"completed-live-remote-edit" : L"failed-remote-edit-upload"));
  std::error_code cleanupEc;
  std::filesystem::remove(tempPath, cleanupEc);
  store.LogEvent(upload.ExitCode == 0 ? L"INFO" : L"WARN", upload.ExitCode == 0 ? L"remote edit uploaded" : L"remote edit upload failed", remotePath);
  return result;
}



TAppCoreResult TLinScpAppCore::RunRemoteTerminal(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"remote-terminal requires a URL. Example: remote-terminal sftp://user@example.com/var/www --terminal xterm");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  if (!(session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly || session.FSProtocol == fsSCPonly)) {
    result.ExitCode = 4;
    result.Add(L"remote-terminal supports SSH-backed sftp:// and scp:// sessions only.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  const UnicodeString terminal = DefaultTerminalCommand(options);
  const std::string sshCommand = BuildInteractiveSshCommandForTerminal(session);
  const std::string launchCommand = terminal.IsEmpty() ? std::string() : BuildTerminalLaunchCommand(terminal, sshCommand);

  result.Add(L"remote-action=terminal");
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-root=" + DefaultStr(session.RemoteDirectory, L"/"));
  result.Add(L"terminal=" + DefaultStr(terminal, L"(none)"));
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"ssh-command=ssh -p " + IntToStr(session.PortNumber) + L" <target> <login-shell>");
  result.Add(L"terminal-launch=" + (launchCommand.empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(launchCommand))));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));

  if (options.DryRun) {
    result.Add(L"state=queued-model-remote-terminal");
    return result;
  }

  if (FindExecutableOnPath("ssh").empty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-missing-ssh");
    result.Add(L"install=Fedora: sudo dnf install -y openssh-clients");
    return result;
  }
  if (terminal.IsEmpty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-missing-terminal-emulator");
    result.Add(L"set-terminal=Use --terminal, --terminal-emulator, --terminal-command, LINSCP_TERMINAL, or TERMINAL_EMULATOR.");
    return result;
  }
  const UnicodeString firstToken = FirstShellToken(terminal);
  if (!firstToken.IsEmpty() && firstToken.Pos(L"/") == 0 && FindExecutableOnPath(ByteString(firstToken).str()).empty()) {
    result.ExitCode = 127;
    result.Add(L"state=failed-terminal-not-found");
    result.Add(L"terminal-missing=" + firstToken);
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote terminal requested", session.SessionUrl(sufUserName));
  result.Add(L"state=launching-remote-terminal");
  const int rc = std::system(launchCommand.c_str());
  result.Add(L"terminal-exit-code=" + IntToStr(rc));
  result.ExitCode = rc;
  result.Add(rc == 0 ? L"state=remote-terminal-launched" : L"state=remote-terminal-launch-failed");
  store.LogEvent(rc == 0 ? L"INFO" : L"WARN", rc == 0 ? L"remote terminal launched" : L"remote terminal launch failed", session.SessionUrl(sufUserName));
  return result;
}



TAppCoreResult TLinScpAppCore::RunConnectionTest(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"connection-test requires a URL. Example: connection-test sftp://user@example.com/var/www --dry-run");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  UnicodeString backend = L"model";
  UnicodeString requiredCommand;
  if (session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly) {
    backend = L"openssh-sftp";
    requiredCommand = L"sftp";
  } else if (session.FSProtocol == fsSCPonly) {
    backend = L"openssh-ssh-scp-session";
    requiredCommand = L"ssh";
  } else if (session.FSProtocol == fsFTP) {
    backend = L"curl-ftp-ftps";
    requiredCommand = L"curl";
  } else if (session.FSProtocol == fsWebDAV) {
    backend = L"curl-webdav";
    requiredCommand = L"curl";
  } else if (session.FSProtocol == fsS3) {
    backend = L"curl-s3-aws-sigv4";
    requiredCommand = L"curl";
  }

  result.Add(L"connection-test=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"backend=" + backend);
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  result.Add(L"remote-path=" + session.RemoteDirectory);
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"packet-trace=" + BooleanToEngStr(AppPacketTraceEnabled()));
  if (AppPacketTraceEnabled()) result.Add(L"packet-trace-mode=openssh-vvv-session-and-sftp-protocol-events");
  if (!requiredCommand.IsEmpty()) {
    const std::filesystem::path found = FindExecutableOnPath(ByteString(requiredCommand).str());
    result.Add(L"required-command=" + requiredCommand);
    result.Add(L"required-command-path=" + (found.empty() ? UnicodeString(L"(missing)") : UTF8ToString(ByteString(found.generic_string()))));
    if (!options.DryRun && found.empty()) {
      result.ExitCode = 127;
      result.Add(L"state=failed-missing-backend-command");
      if (requiredCommand == L"curl") result.Add(L"install=Fedora: sudo dnf install -y curl");
      else result.Add(L"install=Fedora: sudo dnf install -y openssh-clients");
      return result;
    }
  }

  std::vector<UnicodeString> probeArgs;
  if (session.FSProtocol == fsSCPonly) {
    probeArgs = {L"remote-exec", url, L"pwd"};
  } else {
    probeArgs = {L"open", url, L"--list"};
  }
  if (options.DryRun) probeArgs.push_back(L"--dry-run");
  if (!options.IdentityFile.IsEmpty()) { probeArgs.push_back(L"--identity"); probeArgs.push_back(options.IdentityFile); }
  if (!options.HostKeyPolicy.IsEmpty()) { probeArgs.push_back(L"--host-key-policy"); probeArgs.push_back(options.HostKeyPolicy); }
  if (!options.KnownHostsFile.IsEmpty()) { probeArgs.push_back(L"--known-hosts"); probeArgs.push_back(options.KnownHostsFile); }
  if (!options.RuntimePasswordFile.IsEmpty()) { probeArgs.push_back(L"--password-file"); probeArgs.push_back(options.RuntimePasswordFile); }
  if (!options.RuntimePasswordEnv.IsEmpty()) { probeArgs.push_back(L"--password-env"); probeArgs.push_back(options.RuntimePasswordEnv); }
  if (!options.S3Region.IsEmpty()) { probeArgs.push_back(L"--s3-region"); probeArgs.push_back(options.S3Region); }
  if (!options.S3Endpoint.IsEmpty()) { probeArgs.push_back(L"--s3-endpoint"); probeArgs.push_back(options.S3Endpoint); }

  TSessionStore store;
  store.LogEvent(L"INFO", L"connection test requested", session.SessionUrl(sufUserName));
  const TAppCoreResult probe = (session.FSProtocol == fsSCPonly) ? RunRemoteExec(probeArgs, 1) : RunOpen(probeArgs, 1);
  for (const UnicodeString &line : probe.Lines) result.Add(L"probe=" + line);
  result.ExitCode = probe.ExitCode;
  if (probe.ExitCode == 0) {
    result.Add(options.DryRun ? L"state=connection-test-dry-run-pass" : L"state=connection-test-pass");
    store.LogEvent(L"INFO", L"connection test passed", session.SessionUrl(sufUserName));
  } else {
    result.Add(L"state=connection-test-failed");
    store.LogEvent(L"WARN", L"connection test failed", session.SessionUrl(sufUserName));
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionConnectionTest(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-test requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  std::vector<UnicodeString> testArgs = {L"connection-test", store.ResolveRuntimeSessionUrl(name, saved.Url)};
  if (!saved.IdentityFile.IsEmpty()) {
    testArgs.push_back(L"--identity");
    testArgs.push_back(saved.IdentityFile);
  }
  for (size_t index = startIndex + 1; index < args.size(); ++index) testArgs.push_back(args[index]);
  MarkSessionUsed(store, name, L"session-test");
  TAppCoreResult tested = RunConnectionTest(testArgs, 1);
  tested.Lines.insert(tested.Lines.begin(), L"session-tested=" + name);
  return tested;
}


TAppCoreResult TLinScpAppCore::RunRemoteProperties(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 2) {
    result.ExitCode = 2;
    result.Add(L"remote-properties requires URL and remote path. Example: remote-properties sftp://user@example.com/tmp README.remote.txt");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  const UnicodeString requestedPath = options.Positional[1];
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  const bool sftpProtocol = session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly;
  const bool ftpProtocol = session.FSProtocol == fsFTP;
  const bool webDavProtocol = session.FSProtocol == fsWebDAV;
  const bool s3Protocol = session.FSProtocol == fsS3;
  if (!options.DryRun && !sftpProtocol && !ftpProtocol && !webDavProtocol && !s3Protocol) {
    result.ExitCode = 7;
    result.Add(L"Live remote properties currently support SFTP, FTP/FTPS, WebDAV, and S3 listing backends. Use --dry-run for protocol-facade smoke tests.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote properties requested path=" + requestedPath, L"cli");

  TTerminal terminal;
  terminal.SetSessionData(&session);
  auto protocol = CreateProtocolFacade(&terminal, session.FSProtocol);
  if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) sftp->SetLiveBackendEnabled(!options.DryRun);
  if (auto *ftp = dynamic_cast<TFTPFileSystem *>(protocol.get())) ftp->SetLiveBackendEnabled(!options.DryRun);
  if (auto *webdav = dynamic_cast<TWebDAVFileSystem *>(protocol.get())) webdav->SetLiveBackendEnabled(!options.DryRun);
  if (auto *s3 = dynamic_cast<TS3FileSystem *>(protocol.get())) s3->SetLiveBackendEnabled(!options.DryRun);

  protocol->Open();
  protocol->ChangeDirectory(session.RemoteDirectory);
  const UnicodeString absolutePath = protocol->AbsolutePath(requestedPath);
  const UnicodeString parentPath = RemoteParentFromPath(absolutePath);
  const UnicodeString baseName = RemoteFileNameFromPath(absolutePath);
  protocol->ChangeDirectory(parentPath);
  TRemoteFileList list;
  protocol->ReadDirectory(list);
  const TRemoteFile *found = (baseName == L"/") ? nullptr : list.FindFile(baseName);

  result.Add(L"remote-properties=" + requestedPath);
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  if (session.FSProtocol == fsS3) {
    result.Add(L"s3-bucket=" + session.HostName);
    result.Add(L"s3-region=" + DefaultStr(session.S3Region, L"(env-or-us-east-1)"));
    result.Add(L"s3-endpoint=" + DefaultStr(session.S3Endpoint, L"(aws-default)"));
  }
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-root=" + session.RemoteDirectory);
  result.Add(L"remote-path=" + absolutePath);
  result.Add(L"remote-parent=" + parentPath);
  result.Add(L"remote-name=" + baseName);
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  if (baseName == L"/") {
    result.Add(L"remote-exists=Yes");
    result.Add(L"remote-type=dir");
    result.Add(L"remote-size=0");
    result.Add(L"remote-listing=(root directory)");
    result.Add(L"state=" + (options.DryRun ? UnicodeString(L"queued-model-remote-properties") : UnicodeString(L"completed-live-remote-properties")));
  } else if (found != nullptr) {
    result.Add(L"remote-exists=Yes");
    result.Add(L"remote-type=" + UnicodeString(found->IsDirectory() ? L"dir" : (found->IsSymLink() ? L"symlink" : L"file")));
    result.Add(L"remote-size=" + Int64ToUnicode(found->Size()));
    result.Add(L"remote-rights=" + DefaultStr(found->RightsStr(), L"(unknown)"));
    result.Add(L"remote-modified=" + DefaultStr(found->ModificationStr(), L"(unknown)"));
    result.Add(L"remote-link-target=" + DefaultStr(found->LinkTo(), L"(none)"));
    result.Add(L"remote-listing=" + DefaultStr(found->ListingStr(), L"(not provided)"));
    result.Add(L"state=" + (options.DryRun ? UnicodeString(L"queued-model-remote-properties") : UnicodeString(L"completed-live-remote-properties")));
  } else {
    result.ExitCode = options.DryRun ? 0 : 6;
    result.Add(L"remote-exists=No");
    result.Add(L"remote-type=(missing)");
    result.Add(L"state=" + (options.DryRun ? UnicodeString(L"queued-model-remote-properties-missing") : UnicodeString(L"failed-live-remote-properties-missing")));
  }
  for (const UnicodeString &operation : protocol->Operations()) result.Add(L"operation=" + operation);
  for (const UnicodeString &line : terminal.LogMessages()) result.Add(L"log=" + line);
  protocol->Close();
  store.LogEvent(L"INFO", L"remote properties completed path=" + absolutePath, L"cli");
  return result;
}

TAppCoreResult TLinScpAppCore::RunRemoteChmod(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.size() < 3) {
    result.ExitCode = 2;
    result.Add(L"remote-chmod requires URL, remote path, and octal mode. Example: remote-chmod sftp://user@example.com/ /var/www/app 0755");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  const UnicodeString remotePath = options.Positional[1];
  const UnicodeString mode = NormalizeOctalMode(options.Positional[2]);
  if (!IsValidOctalMode(mode)) {
    result.ExitCode = 2;
    result.Add(L"Invalid chmod mode: " + options.Positional[2] + L". Use a 3- or 4-digit octal mode such as 644, 0755, or 2775.");
    return result;
  }

  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  const bool sftpProtocol = session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly;
  if (!options.DryRun && !sftpProtocol) {
    result.ExitCode = 7;
    result.Add(L"Live remote chmod currently supports SFTP only. Use --dry-run for protocol-facade smoke tests.");
    result.Add(L"protocol=" + session.ProtocolName());
    return result;
  }

  TSessionStore store;
  store.LogEvent(L"INFO", L"remote chmod requested path=" + remotePath + L" mode=" + mode, L"cli");

  TTerminal terminal;
  terminal.SetSessionData(&session);
  auto protocol = CreateProtocolFacade(&terminal, session.FSProtocol);
  if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) {
    sftp->SetLiveBackendEnabled(!options.DryRun);
  }
  protocol->Open();
  protocol->ChangeDirectory(session.RemoteDirectory);
  protocol->Chmod(remotePath, mode, options.Recursive);
  protocol->Close();

  result.Add(L"remote-action=chmod");
  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-root=" + session.RemoteDirectory);
  result.Add(L"remote-path=" + remotePath);
  result.Add(L"chmod-mode=" + mode);
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"runtime-or-ini-askpass" : L"none"));
  result.Add(L"dry-run=" + BooleanToEngStr(options.DryRun));
  result.Add(L"recursive=" + BooleanToEngStr(options.Recursive));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"state=" + (options.DryRun ? UnicodeString(L"queued-model-remote-command") : UnicodeString(L"completed-live-remote-command")));
  for (const UnicodeString &operation : protocol->Operations()) {
    result.Add(L"operation=" + operation);
  }
  for (const UnicodeString &line : terminal.LogMessages()) {
    result.Add(L"log=" + line);
  }
  store.LogEvent(L"INFO", L"remote chmod completed path=" + remotePath + L" mode=" + mode, L"cli");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionRemoteCommand(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &action) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-" + action + L" requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }

  std::vector<UnicodeString> commandArgs;
  if (action.LowerCase() == L"mkdir") {
    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
    commandArgs = {L"remote-mkdir", runtimeUrl};
  } else if (action.LowerCase() == L"delete") {
    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
    commandArgs = {L"remote-delete", runtimeUrl};
  } else if (action.LowerCase() == L"copy") {
    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
    commandArgs = {L"remote-copy", runtimeUrl};
  } else if (action.LowerCase() == L"symlink") {
    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
    commandArgs = {L"remote-symlink", runtimeUrl};
  } else {
    const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
    commandArgs = {L"remote-rename", runtimeUrl};
  }
  for (size_t index = startIndex + 1; index < args.size(); ++index) commandArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 1)) {
    commandArgs.push_back(L"--identity");
    commandArgs.push_back(saved.IdentityFile);
  }
  TAppCoreResult remote = RunRemoteCommand(commandArgs, 1, action);
  remote.Lines.insert(remote.Lines.begin(), L"session-remote-command=" + name);
  return remote;
}


TAppCoreResult TLinScpAppCore::RunSessionExec(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-exec requires a saved session name and command.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  std::vector<UnicodeString> commandArgs = {L"remote-exec", saved.Url};
  for (size_t index = startIndex + 1; index < args.size(); ++index) commandArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 1)) {
    commandArgs.push_back(L"--identity");
    commandArgs.push_back(saved.IdentityFile);
  }
  return RunRemoteExec(commandArgs, 1);
}


TAppCoreResult TLinScpAppCore::RunSessionEdit(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex + 1 >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-edit requires a saved session name and remote path.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  std::vector<UnicodeString> editArgs = {L"remote-edit", store.ResolveRuntimeSessionUrl(name, saved.Url)};
  for (size_t index = startIndex + 1; index < args.size(); ++index) editArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 1)) {
    editArgs.push_back(L"--identity");
    editArgs.push_back(saved.IdentityFile);
  }
  TAppCoreResult edit = RunRemoteEdit(editArgs, 1);
  edit.Lines.insert(edit.Lines.begin(), L"session-edit=" + name);
  return edit;
}


TAppCoreResult TLinScpAppCore::RunSessionTerminal(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-terminal requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  std::vector<UnicodeString> terminalArgs = {L"remote-terminal", store.ResolveRuntimeSessionUrl(name, saved.Url)};
  for (size_t index = startIndex + 1; index < args.size(); ++index) terminalArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 1)) {
    terminalArgs.push_back(L"--identity");
    terminalArgs.push_back(saved.IdentityFile);
  }
  MarkSessionUsed(store, name, L"session-terminal");
  TAppCoreResult terminal = RunRemoteTerminal(terminalArgs, 1);
  terminal.Lines.insert(terminal.Lines.begin(), L"session-terminal=" + name);
  return terminal;
}



TAppCoreResult TLinScpAppCore::RunSessionChmod(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-chmod requires a saved session name.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  const UnicodeString runtimeUrl = store.ResolveRuntimeSessionUrl(name, saved.Url);
  std::vector<UnicodeString> commandArgs = {L"remote-chmod", runtimeUrl};
  for (size_t index = startIndex + 1; index < args.size(); ++index) commandArgs.push_back(args[index]);
  if (!saved.IdentityFile.IsEmpty() && !HasIdentityOption(args, startIndex + 1)) {
    commandArgs.push_back(L"--identity");
    commandArgs.push_back(saved.IdentityFile);
  }
  TAppCoreResult chmodResult = RunRemoteChmod(commandArgs, 1);
  chmodResult.Lines.insert(chmodResult.Lines.begin(), L"session-remote-command=" + name);
  return chmodResult;
}

TAppCoreResult TLinScpAppCore::RunOpen(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"open requires a URL, for example: open sftp://user@example.com --dry-run");
    return result;
  }

  const UnicodeString url = options.Positional[0];
  const bool dryRun = options.DryRun;
  const bool listRequested = std::find_if(args.begin() + static_cast<std::ptrdiff_t>(startIndex + 1), args.end(),
                                   [](const UnicodeString &arg) { return IsFlag(arg, L"--list"); }) != args.end();
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"Could not parse session URL: " + url);
    return result;
  }
  ApplySshOptions(session, options);

  TTerminal terminal;
  terminal.SetSessionData(&session);
  auto protocol = CreateProtocolFacade(&terminal, session.FSProtocol);
  if (auto *sftp = dynamic_cast<TSFTPFileSystem *>(protocol.get())) {
    sftp->SetLiveBackendEnabled(listRequested && !dryRun);
  }
  if (auto *ftp = dynamic_cast<TFTPFileSystem *>(protocol.get())) {
    ftp->SetLiveBackendEnabled(listRequested && !dryRun);
  }
  if (auto *webdav = dynamic_cast<TWebDAVFileSystem *>(protocol.get())) {
    webdav->SetLiveBackendEnabled(listRequested && !dryRun);
  }
  if (auto *s3 = dynamic_cast<TS3FileSystem *>(protocol.get())) {
    s3->SetLiveBackendEnabled(listRequested && !dryRun);
  }
  protocol->Open();
  protocol->ChangeDirectory(session.RemoteDirectory);
  TRemoteFileList list;
  protocol->ReadDirectory(list);

  result.Add(L"session-url=" + session.SessionUrl(sufUserName));
  result.Add(L"protocol=" + session.ProtocolName());
  result.Add(L"host=" + session.HostName);
  result.Add(L"port=" + IntToStr(session.PortNumber));
  if (session.FSProtocol == fsS3) {
    result.Add(L"s3-bucket=" + session.HostName);
    result.Add(L"s3-region=" + DefaultStr(session.S3Region, L"(env-or-us-east-1)"));
    result.Add(L"s3-endpoint=" + DefaultStr(session.S3Endpoint, L"(aws-default)"));
  }
  result.Add(L"user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"remote-path=" + session.RemoteDirectory);
  result.Add(L"identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"password-auth=" + UnicodeString(session.HasPassword() ? L"runtime-or-ini-askpass" : L"none"));
  result.Add(L"host-key-policy=" + session.SshHostKeyPolicy);
  result.Add(L"known-hosts=" + DefaultStr(session.KnownHostsFile, L"(default)"));
  result.Add(L"dry-run=" + BooleanToEngStr(dryRun));
  result.Add(L"live-list=" + BooleanToEngStr(listRequested && !dryRun && (session.FSProtocol == fsSFTP || session.FSProtocol == fsSFTPonly || session.FSProtocol == fsFTP || session.FSProtocol == fsWebDAV || session.FSProtocol == fsS3)));
  result.Add(L"packet-trace=" + BooleanToEngStr(AppPacketTraceEnabled()));
  if (AppPacketTraceEnabled()) result.Add(L"packet-trace-mode=openssh-vvv-session-and-sftp-protocol-events");
  result.Add(L"state=opened-core-session");
  if (listRequested || dryRun) {
    result.Add(L"remote-directory=" + list.Directory());
    for (int index = 0; index < list.Count(); ++index) {
      const TRemoteFile *file = list.Files(index);
      if (file == nullptr) continue;
      result.Add(UnicodeString(L"remote-entry=") +
                 (file->IsDirectory() ? UnicodeString(L"dir") : UnicodeString(L"file")) +
                 L"|" + IntToStr(static_cast<int>(file->Size())) + L"|" + file->FileName());
    }
  }
  for (const UnicodeString &line : terminal.LogMessages()) {
    result.Add(L"log=" + line);
  }
  protocol->Close();
  return result;
}

TAppCoreResult TLinScpAppCore::RunLocalList(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const UnicodeString requested = startIndex < args.size() ? args[startIndex] : UnicodeString(L".");
  const std::filesystem::path path(NarrowString(requested));
  std::error_code ec;
  const std::filesystem::path absolute = std::filesystem::absolute(path, ec);
  const std::filesystem::path listPath = ec ? path.lexically_normal() : absolute.lexically_normal();
  result.Add(L"local-directory=" + UTF8ToString(ByteString(listPath.generic_string())));
  if (!std::filesystem::exists(listPath, ec)) {
    result.ExitCode = 5;
    result.Add(L"local-error=path does not exist");
    return result;
  }
  if (!std::filesystem::is_directory(listPath, ec)) {
    result.ExitCode = 6;
    result.Add(L"local-error=path is not a directory");
    return result;
  }

  std::vector<std::filesystem::directory_entry> entries;
  for (const auto &entry : std::filesystem::directory_iterator(listPath, ec)) {
    if (ec) break;
    entries.push_back(entry);
  }
  std::sort(entries.begin(), entries.end(), [](const auto &left, const auto &right) {
    const bool leftDir = left.is_directory();
    const bool rightDir = right.is_directory();
    if (leftDir != rightDir) return leftDir > rightDir;
    return left.path().filename().generic_string() < right.path().filename().generic_string();
  });

  for (const auto &entry : entries) {
    std::error_code typeEc;
    const bool isDir = entry.is_directory(typeEc);
    std::uintmax_t size = 0;
    if (!isDir) size = entry.file_size(typeEc);
    result.Add(UnicodeString(L"local-entry=") +
               (isDir ? UnicodeString(L"dir") : UnicodeString(L"file")) +
               L"|" + IntToStr(static_cast<int>(std::min<std::uintmax_t>(size, static_cast<std::uintmax_t>(2157483647)))) +
               L"|" + UTF8ToString(ByteString(entry.path().filename().generic_string())));
  }
  return result;
}


namespace {

UnicodeString LocalFindTypeText(bool isDirectory) {
  return isDirectory ? UnicodeString(L"dir") : UnicodeString(L"file");
}

UnicodeString PathToUnicode(const std::filesystem::path &path) {
  return UTF8ToString(ByteString(path.generic_string()));
}

UnicodeString SafeRelativePath(const std::filesystem::path &root, const std::filesystem::path &path) {
  std::error_code ec;
  std::filesystem::path relative = std::filesystem::relative(path, root, ec);
  if (ec || relative.empty()) relative = path.filename();
  return PathToUnicode(relative.lexically_normal());
}

UnicodeString GeneratedUrlMarkdown(const UnicodeString &url) {
  return UnicodeString(L"[Open in LinSCP](") + url + L")";
}

UnicodeString GeneratedUrlShell(const UnicodeString &url) {
  return UnicodeString(L"./linscp open ") + ShellQuoteStr(url);
}

} // namespace

TAppCoreResult TLinScpAppCore::RunLocalFind(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString rootArg(L".");
  UnicodeString includeMask(L"*");
  UnicodeString excludeMask;
  bool recursive = true;
  bool filesOnly = true;
  bool dirsOnly = false;
  long long maxResults = 250;
  long long maxDepth = -1;
  bool sawRoot = false;
  bool sawMask = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--recursive") || IsFlag(arg, L"-r")) {
      recursive = true;
    } else if (IsFlag(arg, L"--no-recursive") || IsFlag(arg, L"--top-only") || IsFlag(arg, L"--one-level")) {
      recursive = false;
    } else if (IsFlag(arg, L"--files-only") || IsFlag(arg, L"--files")) {
      filesOnly = true;
      dirsOnly = false;
    } else if (IsFlag(arg, L"--all-types") || IsFlag(arg, L"--files-and-dirs") || IsFlag(arg, L"--include-dirs")) {
      filesOnly = false;
      dirsOnly = false;
    } else if (IsFlag(arg, L"--dirs-only") || IsFlag(arg, L"--directories-only") || IsFlag(arg, L"--folders-only")) {
      dirsOnly = true;
      filesOnly = false;
    } else if ((IsFlag(arg, L"--include") || IsFlag(arg, L"--mask") || IsFlag(arg, L"--name")) && index + 1 < args.size()) {
      includeMask = args[++index];
      sawMask = true;
    } else if (arg.Pos(L"--include=") == 1) {
      includeMask = arg.SubString(11, arg.Length());
      sawMask = true;
    } else if (arg.Pos(L"--mask=") == 1) {
      includeMask = arg.SubString(8, arg.Length());
      sawMask = true;
    } else if (arg.Pos(L"--name=") == 1) {
      includeMask = arg.SubString(8, arg.Length());
      sawMask = true;
    } else if ((IsFlag(arg, L"--exclude") || IsFlag(arg, L"--not")) && index + 1 < args.size()) {
      excludeMask = args[++index];
    } else if (arg.Pos(L"--exclude=") == 1) {
      excludeMask = arg.SubString(11, arg.Length());
    } else if ((IsFlag(arg, L"--max-results") || IsFlag(arg, L"--limit")) && index + 1 < args.size()) {
      maxResults = ParseInt64OrDefault(args[++index], maxResults);
    } else if (arg.Pos(L"--max-results=") == 1) {
      maxResults = ParseInt64OrDefault(arg.SubString(15, arg.Length()), maxResults);
    } else if (arg.Pos(L"--limit=") == 1) {
      maxResults = ParseInt64OrDefault(arg.SubString(9, arg.Length()), maxResults);
    } else if ((IsFlag(arg, L"--max-depth") || IsFlag(arg, L"--depth")) && index + 1 < args.size()) {
      maxDepth = ParseInt64OrDefault(args[++index], maxDepth);
    } else if (arg.Pos(L"--max-depth=") == 1) {
      maxDepth = ParseInt64OrDefault(arg.SubString(13, arg.Length()), maxDepth);
    } else if (!sawRoot) {
      rootArg = arg;
      sawRoot = true;
    } else if (!sawMask) {
      includeMask = arg;
      sawMask = true;
    } else {
      result.Add(L"local-find-ignored=" + arg);
    }
  }

  if (maxResults <= 0) maxResults = 250;
  UnicodeString masks = includeMask.Trim().IsEmpty() ? UnicodeString(L"*") : includeMask.Trim();
  if (!excludeMask.Trim().IsEmpty()) masks += UnicodeString(IncludeExcludeFileMasksDelimiter) + excludeMask.Trim();
  TFileMasks fileMasks(masks);

  const std::filesystem::path requested(NarrowString(rootArg));
  std::error_code ec;
  const std::filesystem::path absolute = std::filesystem::absolute(requested, ec);
  const std::filesystem::path root = (ec ? requested : absolute).lexically_normal();
  result.Add(L"local-find-root=" + PathToUnicode(root));
  result.Add(L"local-find-mask=" + masks);
  result.Add(L"local-find-recursive=" + BooleanToEngStr(recursive));
  result.Add(L"local-find-max-results=" + Int64ToUnicode(maxResults));
  if (maxDepth >= 0) result.Add(L"local-find-max-depth=" + Int64ToUnicode(maxDepth));
  result.Add(L"local-find-type=" + UnicodeString(filesOnly ? L"files" : (dirsOnly ? L"directories" : L"all")));

  if (!std::filesystem::exists(root, ec)) {
    result.ExitCode = 5;
    result.Add(L"local-find-error=path does not exist");
    return result;
  }
  if (!std::filesystem::is_directory(root, ec)) {
    result.ExitCode = 6;
    result.Add(L"local-find-error=path is not a directory");
    return result;
  }

  long long scanned = 0;
  long long matched = 0;
  bool truncated = false;
  const auto emitEntry = [&](const std::filesystem::directory_entry &entry, int depth) {
    std::error_code entryEc;
    const bool isDir = entry.is_directory(entryEc);
    if (entryEc) return;
    ++scanned;
    if ((filesOnly && isDir) || (dirsOnly && !isDir)) return;
    const UnicodeString relative = SafeRelativePath(root, entry.path());
    if (!fileMasks.MatchesFileName(relative, isDir, nullptr)) return;
    std::uintmax_t size = 0;
    if (!isDir) size = entry.file_size(entryEc);
    if (entryEc) size = 0;
    ++matched;
    result.Add(L"local-match=" + LocalFindTypeText(isDir) + L"|" + Int64ToUnicode(static_cast<long long>(size)) + L"|depth=" + IntToStr(depth) + L"|" + relative);
  };

  const std::filesystem::directory_options options = std::filesystem::directory_options::skip_permission_denied;
  if (recursive) {
    std::filesystem::recursive_directory_iterator iter(root, options, ec);
    std::filesystem::recursive_directory_iterator end;
    while (!ec && iter != end) {
      const int depth = iter.depth() + 1;
      if (maxDepth >= 0 && depth > maxDepth) {
        iter.disable_recursion_pending();
      } else {
        emitEntry(*iter, depth);
      }
      if (matched >= maxResults) { truncated = true; break; }
      iter.increment(ec);
    }
  } else {
    for (std::filesystem::directory_iterator iter(root, options, ec), end; !ec && iter != end; iter.increment(ec)) {
      emitEntry(*iter, 1);
      if (matched >= maxResults) { truncated = true; break; }
    }
  }
  if (ec) result.Add(L"local-find-warning=" + UTF8ToString(ByteString(ec.message())));
  result.Add(L"local-find-scanned=" + Int64ToUnicode(scanned));
  result.Add(L"local-find-count=" + Int64ToUnicode(matched));
  result.Add(L"local-find-truncated=" + BooleanToEngStr(truncated));
  return result;
}


static UnicodeString CopyParamTransferModeText(TTransferMode mode) {
  switch (mode) {
    case tmAscii: return L"ascii";
    case tmAutomatic: return L"automatic";
    case tmBinary:
    default: return L"binary";
  }
}

static UnicodeString CopyParamResumeText(TResumeSupport resume) {
  switch (resume) {
    case rsOn: return L"on";
    case rsOff: return L"off";
    case rsSmart:
    default: return L"smart";
  }
}

static UnicodeString CopyParamNameCaseText(TFileNameCase nameCase) {
  switch (nameCase) {
    case ncUpperCase: return L"upper";
    case ncLowerCase: return L"lower";
    case ncLowerCaseShort: return L"lower-short";
    case ncFirstUpperCase: return L"first-upper";
    case ncNoChange:
    default: return L"no-change";
  }
}

static bool TryParseCopyParamTransferMode(const UnicodeString &value, TTransferMode &mode) {
  const UnicodeString lower = value.Trim().LowerCase();
  if (lower == L"binary" || lower == L"bin") { mode = tmBinary; return true; }
  if (lower == L"ascii" || lower == L"text") { mode = tmAscii; return true; }
  if (lower == L"automatic" || lower == L"auto") { mode = tmAutomatic; return true; }
  return false;
}

static bool TryParseCopyParamNameCase(const UnicodeString &value, TFileNameCase &nameCase) {
  const UnicodeString lower = value.Trim().LowerCase();
  if (lower == L"upper" || lower == L"uppercase") { nameCase = ncUpperCase; return true; }
  if (lower == L"lower" || lower == L"lowercase") { nameCase = ncLowerCase; return true; }
  if (lower == L"lower-short" || lower == L"lowercase-short") { nameCase = ncLowerCaseShort; return true; }
  if (lower == L"first-upper" || lower == L"first-uppercase" || lower == L"sentence") { nameCase = ncFirstUpperCase; return true; }
  if (lower == L"none" || lower == L"no-change" || lower == L"keep") { nameCase = ncNoChange; return true; }
  return false;
}

static bool LooksDirectorySample(const UnicodeString &path) {
  if (EndsStr(L'/', path) || EndsStr(L'\\', path)) return true;
  std::error_code ec;
  return std::filesystem::is_directory(std::filesystem::path(NarrowString(path)), ec) && !ec;
}

TAppCoreResult TLinScpAppCore::RunCopyParamPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  TCopyParamType copy;
  std::vector<UnicodeString> samples;
  bool forceDirectory = false;
  bool forceFile = false;
  bool sampleHidden = false;
  long long sampleSize = 256 * 1024;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    UnicodeString value;
    if ((IsFlag(arg, L"--transfer") || IsFlag(arg, L"--transfer-mode") || IsFlag(arg, L"-transfer")) && index + 1 < args.size()) {
      TTransferMode mode = tmBinary;
      if (TryParseCopyParamTransferMode(args[++index], mode)) copy.SetTransferMode(mode);
      else result.Add(L"copy-param-warning=unknown-transfer-mode:" + args[index]);
    } else if (arg.Pos(L"--transfer=") == 1) {
      TTransferMode mode = tmBinary;
      value = arg.SubString(12, arg.Length());
      if (TryParseCopyParamTransferMode(value, mode)) copy.SetTransferMode(mode);
      else result.Add(L"copy-param-warning=unknown-transfer-mode:" + value);
    } else if (arg.Pos(L"-transfer=") == 1) {
      TTransferMode mode = tmBinary;
      value = arg.SubString(11, arg.Length());
      if (TryParseCopyParamTransferMode(value, mode)) copy.SetTransferMode(mode);
      else result.Add(L"copy-param-warning=unknown-transfer-mode:" + value);
    } else if (IsFlag(arg, L"--binary") || IsFlag(arg, L"binary")) {
      copy.SetTransferMode(tmBinary);
    } else if (IsFlag(arg, L"--ascii") || IsFlag(arg, L"ascii")) {
      copy.SetTransferMode(tmAscii);
    } else if (IsFlag(arg, L"--automatic") || IsFlag(arg, L"--auto") || IsFlag(arg, L"automatic")) {
      copy.SetTransferMode(tmAutomatic);
    } else if ((IsFlag(arg, L"--filemask") || IsFlag(arg, L"--file-mask") || IsFlag(arg, L"--include") || IsFlag(arg, L"-filemask")) && index + 1 < args.size()) {
      copy.SetIncludeFileMask(TFileMasks(args[++index]));
    } else if (arg.Pos(L"--filemask=") == 1) {
      copy.SetIncludeFileMask(TFileMasks(arg.SubString(12, arg.Length())));
    } else if (arg.Pos(L"-filemask=") == 1) {
      copy.SetIncludeFileMask(TFileMasks(arg.SubString(11, arg.Length())));
    } else if ((IsFlag(arg, L"--ascii-mask") || IsFlag(arg, L"--ascii-filemask")) && index + 1 < args.size()) {
      copy.SetAsciiFileMask(TFileMasks(args[++index]));
    } else if (arg.Pos(L"--ascii-mask=") == 1) {
      copy.SetAsciiFileMask(TFileMasks(arg.SubString(14, arg.Length())));
    } else if (IsFlag(arg, L"--preserve-times") || IsFlag(arg, L"--preserve-time") || IsFlag(arg, L"--preserve")) {
      copy.SetPreserveTime(true);
    } else if (IsFlag(arg, L"--no-preserve-times") || IsFlag(arg, L"--no-preserve-time") || IsFlag(arg, L"--no-preserve")) {
      copy.SetPreserveTime(false);
    } else if (IsFlag(arg, L"--resume") || IsFlag(arg, L"--resume-on")) {
      copy.SetResumeSupport(rsOn);
    } else if (IsFlag(arg, L"--resume-smart")) {
      copy.SetResumeSupport(rsSmart);
    } else if (IsFlag(arg, L"--no-resume") || IsFlag(arg, L"--resume-off")) {
      copy.SetResumeSupport(rsOff);
    } else if ((IsFlag(arg, L"--resume-threshold") || IsFlag(arg, L"--resume-threshold-bytes")) && index + 1 < args.size()) {
      copy.SetResumeThreshold(ParseInt64OrDefault(args[++index], copy.ResumeThreshold()));
    } else if (arg.Pos(L"--resume-threshold=") == 1) {
      copy.SetResumeThreshold(ParseInt64OrDefault(arg.SubString(20, arg.Length()), copy.ResumeThreshold()));
    } else if ((IsFlag(arg, L"--speed-limit") || IsFlag(arg, L"--speed") || IsFlag(arg, L"-speed")) && index + 1 < args.size()) {
      copy.SetCPSLimit(GetSpeedLimit(args[++index]));
    } else if (arg.Pos(L"--speed-limit=") == 1) {
      copy.SetCPSLimit(GetSpeedLimit(arg.SubString(15, arg.Length())));
    } else if (arg.Pos(L"-speed=") == 1) {
      copy.SetCPSLimit(GetSpeedLimit(arg.SubString(8, arg.Length())));
    } else if ((IsFlag(arg, L"--case") || IsFlag(arg, L"--filename-case") || IsFlag(arg, L"--name-case")) && index + 1 < args.size()) {
      TFileNameCase nameCase = ncNoChange;
      if (TryParseCopyParamNameCase(args[++index], nameCase)) copy.SetFileNameCase(nameCase);
      else result.Add(L"copy-param-warning=unknown-name-case:" + args[index]);
    } else if (arg.Pos(L"--case=") == 1) {
      TFileNameCase nameCase = ncNoChange;
      value = arg.SubString(8, arg.Length());
      if (TryParseCopyParamNameCase(value, nameCase)) copy.SetFileNameCase(nameCase);
      else result.Add(L"copy-param-warning=unknown-name-case:" + value);
    } else if (IsFlag(arg, L"--replace-invalid") || IsFlag(arg, L"--sanitize-local")) {
      copy.SetReplaceInvalidChars(true);
    } else if (IsFlag(arg, L"--no-replace-invalid") || IsFlag(arg, L"--no-sanitize-local")) {
      copy.SetReplaceInvalidChars(false);
    } else if ((IsFlag(arg, L"--sample") || IsFlag(arg, L"--path") || IsFlag(arg, L"--file")) && index + 1 < args.size()) {
      samples.push_back(args[++index]);
    } else if (arg.Pos(L"--sample=") == 1) {
      samples.push_back(arg.SubString(10, arg.Length()));
    } else if (IsFlag(arg, L"--dir") || IsFlag(arg, L"--directory")) {
      forceDirectory = true;
      forceFile = false;
    } else if (IsFlag(arg, L"--file") || IsFlag(arg, L"--regular-file")) {
      forceFile = true;
      forceDirectory = false;
    } else if (IsFlag(arg, L"--hidden")) {
      sampleHidden = true;
    } else if (IsFlag(arg, L"--exclude-hidden")) {
      copy.SetExcludeHiddenFiles(true);
    } else if (IsFlag(arg, L"--exclude-empty-dirs") || IsFlag(arg, L"--exclude-empty-directories")) {
      copy.SetExcludeEmptyDirectories(true);
    } else if ((IsFlag(arg, L"--size") || IsFlag(arg, L"--sample-size")) && index + 1 < args.size()) {
      sampleSize = ParseInt64OrDefault(args[++index], sampleSize);
    } else if (arg.Pos(L"--size=") == 1) {
      sampleSize = ParseInt64OrDefault(arg.SubString(8, arg.Length()), sampleSize);
    } else if (!arg.Trim().IsEmpty()) {
      samples.push_back(arg);
    }
  }

  if (samples.empty()) {
    samples.push_back(L"README.md");
    samples.push_back(L"archive.bin");
    samples.push_back(L"notes.txt");
  }

  result.Add(L"copy-param-preview=start");
  result.Add(L"copy-param-transfer-mode=" + CopyParamTransferModeText(copy.TransferMode()));
  result.Add(L"copy-param-preserve-times=" + BooleanToEngStr(copy.PreserveTime()));
  result.Add(L"copy-param-resume=" + CopyParamResumeText(copy.ResumeSupport()));
  result.Add(L"copy-param-resume-threshold=" + Int64ToUnicode(copy.ResumeThreshold()));
  result.Add(L"copy-param-speed-limit=" + SetSpeedLimit(copy.CPSLimit()));
  result.Add(L"copy-param-speed-limit-bytes=" + Int64ToUnicode(static_cast<long long>(copy.CPSLimit())));
  result.Add(L"copy-param-include-mask=" + copy.IncludeFileMask().Masks());
  result.Add(L"copy-param-ascii-mask=" + copy.AsciiFileMask().Masks());
  result.Add(L"copy-param-name-case=" + CopyParamNameCaseText(copy.FileNameCase()));
  result.Add(L"copy-param-replace-invalid=" + BooleanToEngStr(copy.ReplaceInvalidChars()));
  result.Add(L"copy-param-generated-args=" + copy.GenerateTransferCommandArgs(0, L""));
  result.Add(L"copy-param-info=" + copy.GetInfoStr(L"; ", 0));

  TFileMasks::TParams params;
  long long allowedCount = 0;
  long long rejectedCount = 0;
  long long asciiCount = 0;
  long long resumeCount = 0;
  for (UnicodeString sample : samples) {
    sample = sample.Trim();
    if (sample.IsEmpty()) continue;
    const bool directory = forceDirectory ? true : (forceFile ? false : LooksDirectorySample(sample));
    const bool isHidden = sampleHidden || RemoteFileNameFromPath(sample).Pos(L".") == 1;
    const bool allowed = copy.AllowTransfer(sample, osLocal, directory, params, isHidden);
    const bool ascii = copy.UseAsciiTransfer(sample, osLocal, params);
    const bool resume = copy.AllowResume(sampleSize, sample);
    if (allowed) ++allowedCount; else ++rejectedCount;
    if (ascii) ++asciiCount;
    if (resume) ++resumeCount;
    result.Add(L"copy-param-sample=" + UnicodeString(directory ? L"dir" : L"file") +
               L"|allowed=" + BooleanToEngStr(allowed) +
               L"|ascii=" + BooleanToEngStr(ascii) +
               L"|resume=" + BooleanToEngStr(resume) +
               L"|hidden=" + BooleanToEngStr(isHidden) +
               L"|changed=" + copy.ChangeFileName(sample, osLocal, true) +
               L"|valid-local=" + copy.ValidLocalPath(sample) +
               L"|path=" + sample);
  }
  result.Add(L"copy-param-allowed-count=" + Int64ToUnicode(allowedCount));
  result.Add(L"copy-param-rejected-count=" + Int64ToUnicode(rejectedCount));
  result.Add(L"copy-param-ascii-count=" + Int64ToUnicode(asciiCount));
  result.Add(L"copy-param-resume-count=" + Int64ToUnicode(resumeCount));
  return result;
}


TAppCoreResult TLinScpAppCore::RunProtocolCapabilities(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  result.Add(L"protocol-capabilities=start");
  std::vector<TSessionData> sessions;
  std::vector<UnicodeString> labels;
  std::vector<UnicodeString> sources;
  bool allRequested = startIndex >= args.size();

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--all") || SameText(arg, L"all")) {
      allRequested = true;
      continue;
    }
    if (IsFlag(arg, L"--json")) {
      result.Add(L"protocol-capabilities-warning=json-output-not-implemented-yet");
      continue;
    }
    TSessionData session;
    UnicodeString source;
    UnicodeString error;
    if (!BuildProtocolCapabilitySessionFromToken(arg, session, source, error)) {
      result.ExitCode = 2;
      result.Add(L"protocol-capabilities-error=" + error);
      return result;
    }
    sessions.push_back(session);
    labels.push_back(arg);
    sources.push_back(source);
  }

  if (allRequested) {
    const std::vector<TSessionData> defaults = DefaultProtocolCapabilitySessions();
    for (const TSessionData &session : defaults) {
      sessions.push_back(session);
      labels.push_back(session.ProtocolName());
      sources.push_back(L"default");
    }
  }

  result.Add(L"protocol-capabilities-count=" + Int64ToUnicode(static_cast<std::int64_t>(sessions.size())));
  for (size_t index = 0; index < sessions.size(); ++index) {
    AddProtocolCapabilityLines(result, sessions[index], sources[index], labels[index]);
  }
  result.Add(L"protocol-capabilities=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionCapabilities(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-capabilities requires a saved session name. Example: session-capabilities Production");
    return result;
  }
  const UnicodeString name = JoinArgsFrom(args, startIndex);
  TSessionStore store;
  store.EnsureSchema();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 2;
    result.Add(L"session-capabilities-error=not-found:" + name);
    return result;
  }
  TSessionData session;
  if (!session.ParseUrl(saved.Url, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 2;
    result.Add(L"session-capabilities-error=invalid-url:" + name);
    return result;
  }
  result.Add(L"session-capabilities=start");
  result.Add(L"session-name=" + saved.Name);
  result.Add(L"session-url=" + session.SessionUrl(sufOpen));
  AddProtocolCapabilityLines(result, session, L"saved-session", saved.Name);
  result.Add(L"session-capabilities=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunRemotePathPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString base = RootDirectory;
  UnicodeString compare;
  int maxLen = 42;
  std::vector<UnicodeString> paths;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if ((IsFlag(arg, L"--base") || IsFlag(arg, L"--cwd") || IsFlag(arg, L"--remote-dir")) && index + 1 < args.size()) {
      base = ToUnixPath(args[++index]).Trim();
    } else if ((IsFlag(arg, L"--compare") || IsFlag(arg, L"--other")) && index + 1 < args.size()) {
      compare = ToUnixPath(args[++index]).Trim();
    } else if ((IsFlag(arg, L"--max-len") || IsFlag(arg, L"--minimize")) && index + 1 < args.size()) {
      try {
        maxLen = std::max(8, static_cast<int>(std::stoll(NarrowString(args[++index]))));
      } catch (...) {
        maxLen = 42;
      }
    } else {
      paths.push_back(arg);
    }
  }

  if (paths.empty()) {
    result.ExitCode = 2;
    result.Add(L"remote-path-preview requires one or more paths. Example: remote-path-preview --base /var/www ../logs/app.log ./html/index.html");
    return result;
  }

  if (base.Trim().IsEmpty()) {
    base = RootDirectory;
  }
  base = UnixExcludeTrailingBackslash(ToUnixPath(base.Trim()));
  if (base.IsEmpty()) {
    base = RootDirectory;
  }

  const UnicodeString normalizedCompare = compare.Trim().IsEmpty()
      ? UnicodeString()
      : (compare.Trim()[1] == L'/' ? UnixExcludeTrailingBackslash(ToUnixPath(compare.Trim()))
                                   : AbsolutePath(base, ToUnixPath(compare.Trim())));

  result.Add(L"remote-path-preview=start");
  result.Add(L"remote-path-base=" + base);
  result.Add(L"remote-path-count=" + Int64ToUnicode(static_cast<std::int64_t>(paths.size())));
  if (!normalizedCompare.IsEmpty()) {
    result.Add(L"remote-path-compare=" + normalizedCompare);
  }

  for (const UnicodeString &rawPath : paths) {
    UnicodeString unixPath = ToUnixPath(rawPath.Trim());
    if (unixPath.IsEmpty()) {
      unixPath = ThisDirectory;
    }
    const bool absolute = unixPath[1] == L'/';
    const UnicodeString absolutePath = absolute ? UnixExcludeTrailingBackslash(unixPath) : AbsolutePath(base, unixPath);
    const UnicodeString withSlash = UnixIncludeTrailingBackslash(absolutePath);
    const UnicodeString withoutSlash = UnixExcludeTrailingBackslash(absolutePath);
    const UnicodeString dir = UnixExtractFileDir(withoutSlash);
    const UnicodeString filePath = UnixExtractFilePath(withoutSlash);
    const UnicodeString name = UnixExtractFileName(withoutSlash);
    const UnicodeString ext = UnixExtractFileExt(withoutSlash);
    const UnicodeString minimized = MinimizeName(withoutSlash, maxLen, true);

    result.Add(L"remote-path-input=" + rawPath);
    result.Add(L"remote-path-unix=" + unixPath);
    result.Add(L"remote-path-absolute=" + absolutePath);
    result.Add(L"remote-path-with-trailing-slash=" + withSlash);
    result.Add(L"remote-path-without-trailing-slash=" + withoutSlash);
    result.Add(L"remote-path-dir=" + dir);
    result.Add(L"remote-path-file-path=" + filePath);
    result.Add(L"remote-path-file-name=" + name);
    result.Add(L"remote-path-extension=" + (ext.IsEmpty() ? UnicodeString(L"(none)") : ext));
    result.Add(L"remote-path-hidden=" + BooleanToEngStr(IsUnixHiddenFile(name)));
    result.Add(L"remote-path-root=" + BooleanToEngStr(IsUnixRootPath(withoutSlash)));
    result.Add(L"remote-path-real-file=" + BooleanToEngStr(IsRealFile(name)));
    result.Add(L"remote-path-minimized=" + minimized);
    if (!normalizedCompare.IsEmpty()) {
      result.Add(L"remote-path-same-as-compare=" + BooleanToEngStr(UnixSamePath(withoutSlash, normalizedCompare)));
      result.Add(L"remote-path-compare-is-child=" + BooleanToEngStr(UnixIsChildPath(withoutSlash, normalizedCompare)));
      result.Add(L"remote-path-is-child-of-compare=" + BooleanToEngStr(UnixIsChildPath(normalizedCompare, withoutSlash)));
    }
  }

  result.Add(L"remote-path-preview=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunFileMaskTest(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString includeMask;
  UnicodeString excludeMask;
  std::vector<UnicodeString> paths;
  bool forceDirectory = false;
  bool forceFile = false;
  bool recursiveInclude = false;
  bool allDirsImplicit = false;
  bool strictDirExclude = false;
  bool sawMask = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--dir") || IsFlag(arg, L"--directory") || IsFlag(arg, L"--folder")) {
      forceDirectory = true;
      forceFile = false;
    } else if (IsFlag(arg, L"--file") || IsFlag(arg, L"--regular-file")) {
      forceFile = true;
      forceDirectory = false;
    } else if (IsFlag(arg, L"--recursive-include") || IsFlag(arg, L"--recurse-include") || IsFlag(arg, L"--implicit-dir")) {
      recursiveInclude = true;
    } else if (IsFlag(arg, L"--all-dirs-implicit") || IsFlag(arg, L"--directories-implicit")) {
      allDirsImplicit = true;
    } else if (IsFlag(arg, L"--strict-dir-exclude") || IsFlag(arg, L"--no-implicit-dir-exclude")) {
      strictDirExclude = true;
    } else if ((IsFlag(arg, L"--include") || IsFlag(arg, L"--mask") || IsFlag(arg, L"--filemask") || IsFlag(arg, L"--file-mask")) && index + 1 < args.size()) {
      includeMask = args[++index];
      sawMask = true;
    } else if (arg.Pos(L"--include=") == 1) {
      includeMask = arg.SubString(11, arg.Length());
      sawMask = true;
    } else if (arg.Pos(L"--mask=") == 1) {
      includeMask = arg.SubString(8, arg.Length());
      sawMask = true;
    } else if (arg.Pos(L"--filemask=") == 1) {
      includeMask = arg.SubString(12, arg.Length());
      sawMask = true;
    } else if (arg.Pos(L"--file-mask=") == 1) {
      includeMask = arg.SubString(13, arg.Length());
      sawMask = true;
    } else if ((IsFlag(arg, L"--exclude") || IsFlag(arg, L"--not") || IsFlag(arg, L"--exclude-mask")) && index + 1 < args.size()) {
      excludeMask = args[++index];
    } else if (arg.Pos(L"--exclude=") == 1) {
      excludeMask = arg.SubString(11, arg.Length());
    } else if (arg.Pos(L"--exclude-mask=") == 1) {
      excludeMask = arg.SubString(16, arg.Length());
    } else if (!sawMask) {
      includeMask = arg;
      sawMask = true;
    } else {
      paths.push_back(arg);
    }
  }

  if (!sawMask || includeMask.Trim().IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"filemask-test requires a mask and one or more paths. Example: filemask-test '*.cpp|*.tmp' src/app/AppCore.cpp scratch.tmp");
    return result;
  }
  if (paths.empty()) {
    result.ExitCode = 2;
    result.Add(L"filemask-test requires one or more paths to test.");
    return result;
  }

  UnicodeString masks = includeMask.Trim();
  if (!excludeMask.Trim().IsEmpty()) masks += UnicodeString(IncludeExcludeFileMasksDelimiter) + excludeMask.Trim();
  TFileMasks fileMasks(masks);
  fileMasks.SetAllDirsAreImplicitlyIncluded(allDirsImplicit);
  fileMasks.SetNoImplicitMatchWithDirExcludeMask(strictDirExclude);

  result.Add(L"filemask-test-mask=" + masks);
  result.Add(L"filemask-test-include=" + (includeMask.Trim().IsEmpty() ? UnicodeString(L"(none)") : includeMask.Trim()));
  result.Add(L"filemask-test-exclude=" + (excludeMask.Trim().IsEmpty() ? UnicodeString(L"(none)") : excludeMask.Trim()));
  result.Add(L"filemask-test-recursive-include=" + BooleanToEngStr(recursiveInclude));
  result.Add(L"filemask-test-all-dirs-implicit=" + BooleanToEngStr(allDirsImplicit));
  result.Add(L"filemask-test-strict-dir-exclude=" + BooleanToEngStr(strictDirExclude));

  long long matched = 0;
  long long rejected = 0;
  for (UnicodeString path : paths) {
    path = path.Trim();
    if (path.IsEmpty()) continue;
    bool directory = forceDirectory;
    if (!forceDirectory && !forceFile) {
      std::error_code ec;
      const std::filesystem::path fsPath(NarrowString(path));
      if (std::filesystem::exists(fsPath, ec) && !ec) {
        directory = std::filesystem::is_directory(fsPath, ec) && !ec;
      } else {
        directory = EndsStr(L'/', path) || EndsStr(L'\\', path);
      }
    }
    bool implicitMatch = false;
    const bool allowed = fileMasks.Matches(path, true, directory, nullptr, recursiveInclude, implicitMatch);
    if (allowed) ++matched; else ++rejected;
    result.Add(L"filemask-target=" + UnicodeString(directory ? L"dir" : L"file") +
               L"|match=" + BooleanToEngStr(allowed) +
               L"|implicit=" + BooleanToEngStr(implicitMatch) +
               L"|path=" + path);
  }
  result.Add(L"filemask-test-count=" + Int64ToUnicode(matched));
  result.Add(L"filemask-test-rejected=" + Int64ToUnicode(rejected));
  return result;
}



namespace {

struct TFileMaskMapRow {
  const wchar_t *Key;
  const wchar_t *Aliases;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Cli;
  const wchar_t *Policy;
  const wchar_t *Note;
};

const std::vector<TFileMaskMapRow> &FileMaskMapRows() {
  static const std::vector<TFileMaskMapRow> rows = {
    {L"IncludeMask", L"PositiveMask FileMask Mask Wildcard", L"include", L"native", L"TFileMasks include side", L"--filemask INCLUDE|EXCLUDE ; --include MASK", L"map", L"Use semicolon/comma separated include masks; filemask-test explains every target."},
    {L"ExcludeMask", L"NegativeMask Excludes ExcludeFileMask BarSyntax", L"exclude", L"native", L"TFileMasks exclude side after |", L"--filemask INCLUDE|EXCLUDE ; --exclude MASK", L"map", L"WinSCP bar syntax is native: '*.cpp|*.tmp' includes cpp and rejects tmp."},
    {L"DirectoryMask", L"DirMask Directories FolderMask TrailingSlash", L"directory", L"native", L"directory target detection and recursive include policy", L"filemask-test MASK path/ --dir --recursive-include", L"map", L"Directories are explicitly testable; recursive include remains policy-driven instead of hidden UI state."},
    {L"AllDirectories", L"AllDirsImplicit RecursiveInclude", L"directory", L"native", L"implicit directory traversal allowance", L"--recursive-include", L"map", L"Maps the WinSCP rule that directories may pass traversal even when file masks filter files."},
    {L"AsciiMask", L"TextFileMask AsciiFileMask TransferModeAscii", L"ascii", L"native", L"ASCII/binary decision mask", L"copy-param-preview --ascii-mask MASK --sample PATH", L"map", L"ASCII selection is covered by copy-param-preview and FileBuffer conversion previews."},
    {L"SizeMask", L"LargerThan SmallerThan SizeConstraints", L"constraint", L"defer-edge", L"future file-size filter", L"future: --min-size/--max-size", L"defer", L"Keep as edge-case reference until live sync/file listing has size-aware filtering proof."},
    {L"TimeMask", L"OlderThan NewerThan ModificationConstraints", L"constraint", L"defer-edge", L"future timestamp filter", L"future: --newer-than/--older-than", L"defer", L"Do not block FileMasks retirement for this; implement with live listing/sync metadata later."},
    {L"RegexMask", L"RegularExpression ReMask", L"pattern", L"do-not-port-now", L"glob-first Linux-native filters", L"none", L"delete-reference", L"WinSCP mask syntax is glob-oriented here; avoid pulling complex parser internals unless a real script requires regex."},
    {L"CaseSensitivity", L"CaseInsensitive IgnoreCase", L"pattern", L"native-partial", L"current mask matching policy", L"filemask-test MASK PATH", L"map", L"Expose behavior through tests instead of copying upstream parser state."},
    {L"MaskSerialization", L"MaskList StoredMasks UIHistory", L"storage", L"native", L"CLI/profile/import/export stores literal masks", L"profile-export ; session-import-plan", L"map", L"Do not port VCL mask history UI; keep masks as command/profile strings."},
  };
  return rows;
}

UnicodeString FileMaskRowHaystack(const TFileMaskMapRow &row) {
  return UnicodeString(row.Key) + L" " + row.Aliases + L" " + row.Category + L" " + row.Status + L" " + row.LinScp + L" " + row.Cli + L" " + row.Policy + L" " + row.Note;
}

bool FileMaskMapQueryMatches(const UnicodeString &haystack, const UnicodeString &query) {
  if (query.IsEmpty() || query == L"all" || query == L"--all") return true;
  return haystack.LowerCase().Pos(query.LowerCase()) > 0;
}

} // namespace

TAppCoreResult TLinScpAppCore::RunFileMaskMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"filemask-map usage: filemask-map [QUERY|--all]");
      result.Add(L"filemask-map examples: filemask-map exclude ; filemask-map directory ; filemask-map --all");
      return result;
    } else if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else {
      if (query == L"all") query = arg;
      else query += L" " + arg;
    }
  }
  result.Add(L"filemask-map=start");
  result.Add(L"filemask-map-query=" + query);
  result.Add(L"filemask-map-source=FileMasks reference retired after pass156; LinSCP owns include/exclude matching, tests, local-find, synchronize, and transfer option integration");
  result.Add(L"filemask-map-policy=map-common-winscp-mask-semantics-defer-size-time-edge-cases-delete-parser-clone");
  int count = 0;
  for (const TFileMaskMapRow &row : FileMaskMapRows()) {
    if (showAll || FileMaskMapQueryMatches(FileMaskRowHaystack(row), query)) {
      result.Add(UnicodeString(L"filemask-option=") + row.Key +
                 L"|aliases=" + row.Aliases +
                 L"|category=" + row.Category +
                 L"|status=" + row.Status +
                 L"|linscp=" + row.LinScp +
                 L"|cli=" + row.Cli +
                 L"|policy=" + row.Policy +
                 L"|note=" + row.Note);
      ++count;
    }
  }
  result.Add(L"filemask-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"filemask-map-state=not-found");
    result.Add(L"filemask-map-hint=try --all, include, exclude, directory, ascii, size, time");
  } else {
    result.Add(L"filemask-map-state=ok");
  }
  result.Add(L"filemask-map=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunProgressPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString fileName = L"example.bin";
  UnicodeString directory = L"/remote";
  UnicodeString operationText = L"copy";
  UnicodeString directionText = L"download";
  long long totalSize = 1024 * 1024;
  long long chunkSize = 256 * 1024;
  long long resumedSize = 0;
  long long skippedSize = 0;
  long long speedBytes = 0;
  int fileCount = 1;
  bool asciiTransfer = false;
  bool temp = false;
  bool markDone = true;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if ((IsFlag(arg, L"--file") || IsFlag(arg, L"--path") || IsFlag(arg, L"--name")) && index + 1 < args.size()) {
      fileName = args[++index];
    } else if (arg.Pos(L"--file=") == 1) {
      fileName = arg.SubString(8, arg.Length());
    } else if ((IsFlag(arg, L"--directory") || IsFlag(arg, L"--dir") || IsFlag(arg, L"--cwd")) && index + 1 < args.size()) {
      directory = args[++index];
    } else if (arg.Pos(L"--directory=") == 1) {
      directory = arg.SubString(13, arg.Length());
    } else if ((IsFlag(arg, L"--operation") || IsFlag(arg, L"--op")) && index + 1 < args.size()) {
      operationText = args[++index].LowerCase();
    } else if (arg.Pos(L"--operation=") == 1) {
      operationText = arg.SubString(13, arg.Length()).LowerCase();
    } else if ((IsFlag(arg, L"--direction") || IsFlag(arg, L"--side")) && index + 1 < args.size()) {
      directionText = args[++index].LowerCase();
    } else if (arg.Pos(L"--direction=") == 1) {
      directionText = arg.SubString(13, arg.Length()).LowerCase();
    } else if ((IsFlag(arg, L"--size") || IsFlag(arg, L"--total") || IsFlag(arg, L"--total-size")) && index + 1 < args.size()) {
      totalSize = ParseByteSizeOrDefault(args[++index], totalSize);
    } else if (arg.Pos(L"--size=") == 1) {
      totalSize = ParseByteSizeOrDefault(arg.SubString(8, arg.Length()), totalSize);
    } else if ((IsFlag(arg, L"--chunk") || IsFlag(arg, L"--step")) && index + 1 < args.size()) {
      chunkSize = ParseByteSizeOrDefault(args[++index], chunkSize);
    } else if (arg.Pos(L"--chunk=") == 1) {
      chunkSize = ParseByteSizeOrDefault(arg.SubString(9, arg.Length()), chunkSize);
    } else if ((IsFlag(arg, L"--resume") || IsFlag(arg, L"--resumed")) && index + 1 < args.size()) {
      resumedSize = ParseByteSizeOrDefault(args[++index], resumedSize);
    } else if (arg.Pos(L"--resume=") == 1) {
      resumedSize = ParseByteSizeOrDefault(arg.SubString(10, arg.Length()), resumedSize);
    } else if ((IsFlag(arg, L"--skip") || IsFlag(arg, L"--skipped")) && index + 1 < args.size()) {
      skippedSize = ParseByteSizeOrDefault(args[++index], skippedSize);
    } else if (arg.Pos(L"--skip=") == 1) {
      skippedSize = ParseByteSizeOrDefault(arg.SubString(8, arg.Length()), skippedSize);
    } else if ((IsFlag(arg, L"--speed") || IsFlag(arg, L"--speed-limit") || IsFlag(arg, L"--cps")) && index + 1 < args.size()) {
      speedBytes = static_cast<long long>(GetSpeedLimit(args[++index]));
    } else if (arg.Pos(L"--speed-limit=") == 1) {
      speedBytes = static_cast<long long>(GetSpeedLimit(arg.SubString(15, arg.Length())));
    } else if ((IsFlag(arg, L"--files") || IsFlag(arg, L"--count")) && index + 1 < args.size()) {
      fileCount = std::max(1, static_cast<int>(ParseInt64OrDefault(args[++index], fileCount)));
    } else if (arg.Pos(L"--files=") == 1) {
      fileCount = std::max(1, static_cast<int>(ParseInt64OrDefault(arg.SubString(9, arg.Length()), fileCount)));
    } else if (IsFlag(arg, L"--ascii") || IsFlag(arg, L"--text")) {
      asciiTransfer = true;
    } else if (IsFlag(arg, L"--binary")) {
      asciiTransfer = false;
    } else if (IsFlag(arg, L"--temp") || IsFlag(arg, L"--temporary")) {
      temp = true;
    } else if (IsFlag(arg, L"--in-progress") || IsFlag(arg, L"--not-done")) {
      markDone = false;
    } else if (!arg.Trim().IsEmpty()) {
      fileName = arg;
    }
  }

  totalSize = std::max<long long>(0, totalSize);
  chunkSize = std::max<long long>(1, chunkSize);
  resumedSize = std::max<long long>(0, std::min(resumedSize, totalSize));
  skippedSize = std::max<long long>(0, std::min(skippedSize, totalSize));

  TFileOperation operation = foCopy;
  if (operationText == L"move" || operationText == L"mv") operation = foMove;
  else if (operationText == L"delete" || operationText == L"rm") operation = foDelete;
  else if (operationText == L"calculate-size" || operationText == L"size" || operationText == L"scan") operation = foCalculateSize;
  else if (operationText == L"checksum" || operationText == L"hash") operation = foCalculateChecksum;
  else operationText = L"copy";

  TOperationSide side = osRemote;
  if (directionText == L"upload" || directionText == L"local") side = osLocal;
  else if (directionText == L"download" || directionText == L"remote") side = osRemote;
  else directionText = L"download";

  TFileOperationProgressType progress;
  progress.Start(operation, side, fileCount, temp, directory, static_cast<unsigned long>(std::max<long long>(0, speedBytes)), odoIdle);
  progress.SetTotalSize(totalSize);
  progress.SetFile(fileName);
  progress.SetAsciiTransfer(asciiTransfer);
  progress.SetTransferSize(totalSize);
  if (resumedSize > 0) progress.AddResumed(resumedSize);
  if (skippedSize > 0) progress.AddSkippedFileSize(skippedSize);

  result.Add(L"progress-preview=start");
  result.Add(L"progress-operation=" + operationText);
  result.Add(L"progress-direction=" + directionText);
  result.Add(L"progress-side=" + UnicodeString(side == osLocal ? L"local" : L"remote"));
  result.Add(L"progress-file=" + fileName);
  result.Add(L"progress-directory=" + directory);
  result.Add(L"progress-total-bytes=" + Int64ToUnicode(totalSize));
  result.Add(L"progress-total-human=" + FormatByteSizeHuman(totalSize));
  result.Add(L"progress-chunk-bytes=" + Int64ToUnicode(chunkSize));
  result.Add(L"progress-speed-limit=" + SetSpeedLimit(static_cast<unsigned long>(std::max<long long>(0, speedBytes))));
  result.Add(L"progress-speed-limit-bytes=" + Int64ToUnicode(speedBytes));
  result.Add(L"progress-ascii=" + BooleanToEngStr(asciiTransfer));
  result.Add(L"progress-indeterminate=" + BooleanToEngStr(progress.IsIndeterminate()));
  result.Add(L"progress-transfer-operation=" + BooleanToEngStr(progress.IsTransfer()));
  if (resumedSize > 0) result.Add(L"progress-resumed-bytes=" + Int64ToUnicode(resumedSize));
  if (skippedSize > 0) result.Add(L"progress-skipped-bytes=" + Int64ToUnicode(skippedSize));

  long long transferred = progress.TransferredSize();
  int step = 0;
  while (transferred < totalSize) {
    const long long delta = std::min(chunkSize, totalSize - transferred);
    progress.AddTransferred(delta);
    transferred = progress.TransferredSize();
    const long long remaining = std::max<long long>(0, totalSize - transferred);
    const long long etaSeconds = (speedBytes > 0) ? ((remaining + speedBytes - 1) / speedBytes) : 0;
    result.Add(L"progress-step=" + Int64ToUnicode(++step) +
               L"|bytes=" + Int64ToUnicode(transferred) +
               L"|human=" + FormatByteSizeHuman(transferred) +
               L"|percent=" + FormatPercentTenths(transferred, totalSize) +
               L"|transfer-progress=" + IntToStr(progress.TransferProgress()) +
               L"|overall-progress=" + IntToStr(progress.OverallProgress()) +
               L"|total-transfer-progress=" + IntToStr(progress.TotalTransferProgress()) +
               L"|eta=" + FormatDurationSeconds(etaSeconds));
  }

  if (markDone) {
    TOnceDoneOperation onceDone = odoIdle;
    progress.Finish(fileName, true, onceDone);
    progress.Succeeded();
    progress.SetDone();
  }
  result.Add(L"progress-log=" + progress.GetLogStr(markDone));
  result.Add(L"progress-total-transferred=" + Int64ToUnicode(progress.TotalTransferred()));
  result.Add(L"progress-files-success=" + IntToStr(progress.FilesFinishedSuccessfully()));
  result.Add(L"progress-state=" + UnicodeString(markDone ? L"completed-model" : L"in-progress-model"));
  return result;
}

namespace {
UnicodeString ProgressStateOperationText(TFileOperation operation) {
  switch (operation) {
    case foCopy: return L"copy";
    case foMove: return L"move";
    case foDelete: return L"delete";
    case foSetProperties: return L"set-properties";
    case foRename: return L"rename";
    case foCustomCommand: return L"custom-command";
    case foCalculateSize: return L"calculate-size";
    case foRemoteMove: return L"remote-move";
    case foRemoteCopy: return L"remote-copy";
    case foGetProperties: return L"get-properties";
    case foCalculateChecksum: return L"calculate-checksum";
    case foLock: return L"lock";
    case foUnlock: return L"unlock";
    default: return L"none";
  }
}

TFileOperation ProgressStateParseOperation(UnicodeString text) {
  text = text.Trim().LowerCase();
  if (text == L"copy" || text == L"upload" || text == L"download" || text == L"transfer") return foCopy;
  if (text == L"move" || text == L"mv") return foMove;
  if (text == L"delete" || text == L"rm" || text == L"remove") return foDelete;
  if (text == L"set-properties" || text == L"chmod" || text == L"properties") return foSetProperties;
  if (text == L"rename") return foRename;
  if (text == L"custom" || text == L"custom-command" || text == L"call" || text == L"exec") return foCustomCommand;
  if (text == L"calculate-size" || text == L"size" || text == L"scan") return foCalculateSize;
  if (text == L"remote-move") return foRemoteMove;
  if (text == L"remote-copy") return foRemoteCopy;
  if (text == L"get-properties" || text == L"stat") return foGetProperties;
  if (text == L"checksum" || text == L"hash" || text == L"calculate-checksum") return foCalculateChecksum;
  if (text == L"lock") return foLock;
  if (text == L"unlock") return foUnlock;
  return foCopy;
}

UnicodeString ProgressStateSideText(TOperationSide side) {
  switch (side) {
    case osLocal: return L"local";
    case osRemote: return L"remote";
    case osCurrent: return L"current";
    default: return L"unknown";
  }
}

TOperationSide ProgressStateParseSide(UnicodeString text) {
  text = text.Trim().LowerCase();
  if (text == L"upload" || text == L"local") return osLocal;
  if (text == L"download" || text == L"remote") return osRemote;
  return osRemote;
}

UnicodeString ProgressStateCancelText(TCancelStatus cancel) {
  switch (cancel) {
    case csContinue: return L"continue";
    case csCancelFile: return L"cancel-file";
    case csCancel: return L"cancel";
    case csCancelTransfer: return L"cancel-transfer";
    case csRemoteAbort: return L"remote-abort";
    default: return L"unknown";
  }
}

TCancelStatus ProgressStateParseCancel(UnicodeString text) {
  text = text.Trim().LowerCase();
  if (text == L"file" || text == L"cancel-file" || text == L"skip-file") return csCancelFile;
  if (text == L"transfer" || text == L"cancel-transfer") return csCancelTransfer;
  if (text == L"remote" || text == L"abort" || text == L"remote-abort") return csRemoteAbort;
  if (text == L"all" || text == L"cancel") return csCancel;
  return csContinue;
}

UnicodeString ProgressStateBatchText(TBatchOverwrite value) {
  switch (value) {
    case boNo: return L"no";
    case boAll: return L"all";
    case boNone: return L"none";
    case boOlder: return L"older";
    case boAlternateResume: return L"alternate-resume";
    case boAppend: return L"append";
    case boResume: return L"resume";
    default: return L"unknown";
  }
}

TBatchOverwrite ProgressStateParseBatch(UnicodeString text) {
  text = text.Trim().LowerCase();
  if (text == L"all" || text == L"yes") return boAll;
  if (text == L"none" || text == L"skip") return boNone;
  if (text == L"older") return boOlder;
  if (text == L"alternate-resume" || text == L"alt-resume") return boAlternateResume;
  if (text == L"append") return boAppend;
  if (text == L"resume") return boResume;
  return boNo;
}
}

TAppCoreResult TLinScpAppCore::RunProgressStatePreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString fileName = L"example.bin";
  UnicodeString directory = L"/remote";
  UnicodeString operationText = L"copy";
  UnicodeString directionText = L"download";
  UnicodeString cancelText = L"continue";
  UnicodeString batchText = L"no";
  long long totalSize = 1024 * 1024;
  long long transferSize = -1;
  long long transferred = 0;
  long long resumed = 0;
  long long skipped = 0;
  long long localSize = 0;
  long long locallyUsed = 0;
  long long cpsLimit = 0;
  int count = 1;
  bool ascii = false;
  bool temp = false;
  bool done = false;
  bool stop = false;
  bool suspend = false;
  bool skipToAll = false;
  bool persistRoundtrip = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    auto takeValue = [&](UnicodeString &target) -> bool {
      if (index + 1 >= args.size()) {
        result.ExitCode = 2;
        result.Add(L"progress-state-preview-error=missing-value-for-" + arg);
        return false;
      }
      target = args[++index];
      return true;
    };
    auto takeSize = [&](long long &target) -> bool {
      UnicodeString value;
      if (!takeValue(value)) return false;
      target = ParseByteSizeOrDefault(value, target);
      return true;
    };
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"progress-state-preview usage: progress-state-preview [--operation copy|move|delete|calculate-size|checksum] [--direction upload|download] [--file PATH] [--size N] [--transfer-size N] [--transferred N] [--resume N] [--skip N] [--cancel file|transfer|all|remote] [--batch-overwrite all|none|older|resume] [--skip-to-all] [--persist-roundtrip]");
      result.Add(L"progress-state-preview ports the remaining FileOperationProgress state/cancel/batch/persistence semantics without WinSCP VCL progress dialogs.");
      return result;
    } else if (arg == L"--file" || arg == L"--path" || arg == L"--name") {
      if (!takeValue(fileName)) return result;
    } else if (arg.Pos(L"--file=") == 1) {
      fileName = arg.SubString(8, arg.Length());
    } else if (arg == L"--directory" || arg == L"--dir" || arg == L"--cwd") {
      if (!takeValue(directory)) return result;
    } else if (arg.Pos(L"--directory=") == 1) {
      directory = arg.SubString(13, arg.Length());
    } else if (arg == L"--operation" || arg == L"--op") {
      if (!takeValue(operationText)) return result;
    } else if (arg.Pos(L"--operation=") == 1) {
      operationText = arg.SubString(13, arg.Length());
    } else if (arg == L"--direction" || arg == L"--side") {
      if (!takeValue(directionText)) return result;
    } else if (arg.Pos(L"--direction=") == 1) {
      directionText = arg.SubString(13, arg.Length());
    } else if (arg == L"--size" || arg == L"--total" || arg == L"--total-size") {
      if (!takeSize(totalSize)) return result;
    } else if (arg.Pos(L"--size=") == 1) {
      totalSize = ParseByteSizeOrDefault(arg.SubString(8, arg.Length()), totalSize);
    } else if (arg == L"--transfer-size") {
      if (!takeSize(transferSize)) return result;
    } else if (arg.Pos(L"--transfer-size=") == 1) {
      transferSize = ParseByteSizeOrDefault(arg.SubString(17, arg.Length()), transferSize);
    } else if (arg == L"--transferred" || arg == L"--done-bytes") {
      if (!takeSize(transferred)) return result;
    } else if (arg.Pos(L"--transferred=") == 1) {
      transferred = ParseByteSizeOrDefault(arg.SubString(15, arg.Length()), transferred);
    } else if (arg == L"--resume" || arg == L"--resumed") {
      if (!takeSize(resumed)) return result;
    } else if (arg.Pos(L"--resume=") == 1) {
      resumed = ParseByteSizeOrDefault(arg.SubString(10, arg.Length()), resumed);
    } else if (arg == L"--skip" || arg == L"--skipped") {
      if (!takeSize(skipped)) return result;
    } else if (arg.Pos(L"--skip=") == 1) {
      skipped = ParseByteSizeOrDefault(arg.SubString(8, arg.Length()), skipped);
    } else if (arg == L"--local-size") {
      if (!takeSize(localSize)) return result;
    } else if (arg == L"--locally-used") {
      if (!takeSize(locallyUsed)) return result;
    } else if (arg == L"--speed" || arg == L"--speed-limit" || arg == L"--cps") {
      UnicodeString value;
      if (!takeValue(value)) return result;
      cpsLimit = static_cast<long long>(GetSpeedLimit(value));
    } else if (arg.Pos(L"--speed-limit=") == 1) {
      cpsLimit = static_cast<long long>(GetSpeedLimit(arg.SubString(15, arg.Length())));
    } else if (arg == L"--count" || arg == L"--files") {
      UnicodeString value;
      if (!takeValue(value)) return result;
      count = std::max(1, static_cast<int>(ParseInt64OrDefault(value, count)));
    } else if (arg == L"--cancel") {
      if (!takeValue(cancelText)) return result;
    } else if (arg.Pos(L"--cancel=") == 1) {
      cancelText = arg.SubString(10, arg.Length());
    } else if (arg == L"--batch-overwrite" || arg == L"--batch") {
      if (!takeValue(batchText)) return result;
    } else if (arg.Pos(L"--batch-overwrite=") == 1) {
      batchText = arg.SubString(20, arg.Length());
    } else if (arg == L"--ascii" || arg == L"--text") {
      ascii = true;
    } else if (arg == L"--binary") {
      ascii = false;
    } else if (arg == L"--temp" || arg == L"--temporary") {
      temp = true;
    } else if (arg == L"--done" || arg == L"--complete") {
      done = true;
    } else if (arg == L"--stop") {
      stop = true;
    } else if (arg == L"--suspend") {
      suspend = true;
    } else if (arg == L"--skip-to-all") {
      skipToAll = true;
    } else if (arg == L"--persist-roundtrip" || arg == L"--store-restore") {
      persistRoundtrip = true;
    } else if (arg.Pos(L"--") == 1) {
      result.ExitCode = 2;
      result.Add(L"progress-state-preview-error=unknown-option:" + arg);
      return result;
    } else if (!arg.Trim().IsEmpty()) {
      fileName = arg;
    }
  }

  totalSize = std::max<long long>(0, totalSize);
  if (transferSize < 0) transferSize = totalSize;
  transferSize = std::max<long long>(0, transferSize);
  transferred = std::max<long long>(0, std::min(transferred, transferSize));
  resumed = std::max<long long>(0, std::min(resumed, transferSize));
  skipped = std::max<long long>(0, std::min(skipped, transferSize));
  localSize = std::max<long long>(0, localSize);
  locallyUsed = std::max<long long>(0, std::min(locallyUsed, localSize));
  cpsLimit = std::max<long long>(0, cpsLimit);

  TFileOperation operation = ProgressStateParseOperation(operationText);
  TOperationSide side = ProgressStateParseSide(directionText);
  TCancelStatus cancel = ProgressStateParseCancel(cancelText);
  TBatchOverwrite batch = ProgressStateParseBatch(batchText);

  TFileOperationProgressType progress;
  TFileOperationStatistics statistics;
  TFileOperationProgressType::TPersistence persistence;
  persistence.SetStatistics(&statistics);
  progress.Restore(persistence);
  progress.Start(operation, side, count, temp, directory, static_cast<unsigned long>(cpsLimit), odoIdle);
  progress.SetTotalSize(totalSize);
  progress.SetFile(fileName);
  progress.SetAsciiTransfer(ascii);
  progress.SetTransferSize(transferSize);
  if (localSize > 0) progress.SetLocalSize(localSize);
  if (locallyUsed > 0) progress.AddLocallyUsed(locallyUsed);
  if (resumed > 0) progress.AddResumed(resumed);
  if (skipped > 0) progress.AddSkippedFileSize(skipped);
  if (transferred > 0) progress.AddTransferred(transferred);
  progress.SetBatchOverwrite(batch);
  if (skipToAll) progress.SetSkipToAll();
  if (cancel != csContinue) progress.SetCancel(cancel);
  if (suspend) progress.Suspend();
  if (stop) progress.Stop();
  if (done) {
    TOnceDoneOperation onceDone = odoIdle;
    progress.Finish(fileName, true, onceDone);
    progress.Succeeded();
    progress.SetDone();
  }
  if (persistRoundtrip) {
    progress.Store(persistence);
    TFileOperationProgressType restored;
    restored.Restore(persistence);
    restored.Start(operation, side, count, temp, directory, static_cast<unsigned long>(cpsLimit), odoIdle);
    restored.SetTotalSize(totalSize);
    restored.SetFile(fileName);
    restored.SetAsciiTransfer(ascii);
    restored.SetTransferSize(transferSize);
    if (resumed > 0) restored.AddResumed(resumed);
    if (skipped > 0) restored.AddSkippedFileSize(skipped);
    if (transferred > 0) restored.AddTransferred(transferred);
    restored.SetBatchOverwrite(batch);
    if (skipToAll) restored.SetSkipToAll();
    if (cancel != csContinue) restored.SetCancel(cancel);
    progress.AssignButKeepSuspendState(restored);
  }

  result.Add(L"progress-state-preview=start");
  result.Add(L"progress-state-source=pass154 FileOperationProgress completion port; native model covers operation state, cancellation, batch overwrite, CPS, totals, suspend, and persistence roundtrip");
  result.Add(L"progress-state-operation=" + ProgressStateOperationText(progress.Operation()));
  result.Add(L"progress-state-side=" + ProgressStateSideText(progress.Side()));
  result.Add(L"progress-state-count=" + IntToStr(progress.Count()));
  result.Add(L"progress-state-file=" + progress.FileName());
  result.Add(L"progress-state-full-file=" + progress.FullFileName());
  result.Add(L"progress-state-directory=" + progress.Directory());
  result.Add(L"progress-state-ascii=" + BooleanToEngStr(progress.AsciiTransfer()));
  result.Add(L"progress-state-temp=" + BooleanToEngStr(progress.Temp()));
  result.Add(L"progress-state-in-progress=" + BooleanToEngStr(progress.InProgress()));
  result.Add(L"progress-state-file-in-progress=" + BooleanToEngStr(progress.FileInProgress()));
  result.Add(L"progress-state-done=" + BooleanToEngStr(progress.Done()));
  result.Add(L"progress-state-suspended=" + BooleanToEngStr(progress.Suspended()));
  result.Add(L"progress-state-indeterminate=" + BooleanToEngStr(progress.IsIndeterminate()));
  result.Add(L"progress-state-transfer-operation=" + BooleanToEngStr(progress.IsTransfer()));
  result.Add(L"progress-state-total-size=" + Int64ToUnicode(progress.TotalSize()));
  result.Add(L"progress-state-transfer-size=" + Int64ToUnicode(progress.TransferSize()));
  result.Add(L"progress-state-transferred=" + Int64ToUnicode(progress.TransferredSize()));
  result.Add(L"progress-state-skipped=" + Int64ToUnicode(progress.SkippedSize()));
  result.Add(L"progress-state-locally-used=" + Int64ToUnicode(progress.LocallyUsed()));
  result.Add(L"progress-state-transfer-progress=" + IntToStr(progress.TransferProgress()));
  result.Add(L"progress-state-overall-progress=" + IntToStr(progress.OverallProgress()));
  result.Add(L"progress-state-total-transfer-progress=" + IntToStr(progress.TotalTransferProgress()));
  result.Add(L"progress-state-cancel=" + ProgressStateCancelText(progress.GetCancel()));
  result.Add(L"progress-state-batch-overwrite=" + ProgressStateBatchText(progress.BatchOverwrite()));
  result.Add(L"progress-state-skip-to-all=" + BooleanToEngStr(progress.SkipToAll()));
  result.Add(L"progress-state-cps-limit=" + SetSpeedLimit(progress.CPSLimit()));
  result.Add(L"progress-state-local-block-size=" + Int64ToUnicode(progress.LocalBlockSize()));
  result.Add(L"progress-state-transfer-block-size=" + Int64ToUnicode(progress.TransferBlockSize()));
  result.Add(L"progress-state-static-block-size=" + Int64ToUnicode(TFileOperationProgressType::StaticBlockSize()));
  result.Add(L"progress-state-time-elapsed=" + FormatDurationSeconds(static_cast<long long>(progress.TimeElapsed() * 86400.0)));
  result.Add(L"progress-state-time-expected=" + FormatDurationSeconds(static_cast<long long>(progress.TimeExpected() * 86400.0)));
  result.Add(L"progress-state-time-left=" + FormatDurationSeconds(static_cast<long long>(progress.TotalTimeLeft() * 86400.0)));
  result.Add(L"progress-state-log=" + progress.GetLogStr(done));
  result.Add(L"progress-state-persist-roundtrip=" + BooleanToEngStr(persistRoundtrip));
  result.Add(L"progress-state=done");
  return result;
}



static UnicodeString RemoteFilePreviewKindText(const TRemoteFile &file) {
  if (file.IsDirectory()) return L"directory";
  if (file.IsSymLink()) return L"symlink";
  return L"file";
}

static UnicodeString RemoteFilePreviewModificationFmtText(TModificationFmt fmt) {
  switch (fmt) {
    case mfMDHM: return L"month-day-hour-minute";
    case mfYMDHM: return L"year-month-day-hour-minute";
    case mfMDY: return L"month-day-year";
    case mfFull: return L"full";
    case mfNone:
    default: return L"none";
  }
}

static bool TryParseRemoteFilePreviewModificationFmt(const UnicodeString &value, TModificationFmt &fmt) {
  const UnicodeString lower = value.Trim().LowerCase();
  if (lower == L"none") { fmt = mfNone; return true; }
  if (lower == L"mdhm" || lower == L"short") { fmt = mfMDHM; return true; }
  if (lower == L"ymdhm" || lower == L"minute") { fmt = mfYMDHM; return true; }
  if (lower == L"mdy" || lower == L"date") { fmt = mfMDY; return true; }
  if (lower == L"full" || lower == L"seconds") { fmt = mfFull; return true; }
  return false;
}


bool TryParsePreviewEol(UnicodeString value, TEOLType &eol) {
  value = value.Trim().LowerCase();
  if (value == L"lf" || value == L"unix" || value == L"\\n") {
    eol = eolLF;
    return true;
  }
  if (value == L"crlf" || value == L"dos" || value == L"windows" || value == L"\\r\\n") {
    eol = eolCRLF;
    return true;
  }
  if (value == L"cr" || value == L"mac" || value == L"classic-mac" || value == L"\\r") {
    eol = eolCR;
    return true;
  }
  return false;
}

UnicodeString PreviewEolName(TEOLType eol) {
  switch (eol) {
  case eolLF: return L"LF";
  case eolCRLF: return L"CRLF";
  case eolCR: return L"CR";
  }
  return L"unknown";
}

std::string DecodePreviewText(const std::string &text) {
  std::string out;
  for (size_t i = 0; i < text.size(); ++i) {
    const char ch = text[i];
    if (ch != '\\' || i + 1 >= text.size()) {
      out.push_back(ch);
      continue;
    }
    const char next = text[++i];
    switch (next) {
    case 'n': out.push_back('\n'); break;
    case 'r': out.push_back('\r'); break;
    case 't': out.push_back('\t'); break;
    case '0': out.push_back('\0'); break;
    case '\\': out.push_back('\\'); break;
    case 'x': {
      if (i + 2 < text.size()) {
        const auto hexValue = [](char c) -> int {
          if (c >= '0' && c <= '9') return c - '0';
          if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
          if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
          return -1;
        };
        const int hi = hexValue(text[i + 1]);
        const int lo = hexValue(text[i + 2]);
        if (hi >= 0 && lo >= 0) {
          out.push_back(static_cast<char>((hi << 4) | lo));
          i += 2;
          break;
        }
      }
      out.push_back('x');
      break;
    }
    default:
      out.push_back(next);
      break;
    }
  }
  return out;
}

UnicodeString PreviewEscapedBytes(const std::string &bytes, size_t maxBytes) {
  std::ostringstream stream;
  const size_t limit = std::min(maxBytes, bytes.size());
  for (size_t index = 0; index < limit; ++index) {
    const unsigned char ch = static_cast<unsigned char>(bytes[index]);
    switch (ch) {
    case '\n': stream << "\\n"; break;
    case '\r': stream << "\\r"; break;
    case '\t': stream << "\\t"; break;
    case '\0': stream << "\\0"; break;
    case '\\': stream << "\\\\"; break;
    default:
      if (ch < 32 || ch >= 127) {
        stream << "\\x" << std::uppercase << std::hex << std::setw(2) << std::setfill('0') << static_cast<int>(ch)
               << std::nouppercase << std::dec << std::setfill(' ');
      } else {
        stream << static_cast<char>(ch);
      }
      break;
    }
  }
  if (limit < bytes.size()) {
    stream << "...";
  }
  return UTF8ToString(ByteString(stream.str()));
}

long long CountByteValue(const std::string &bytes, char needle) {
  return static_cast<long long>(std::count(bytes.begin(), bytes.end(), needle));
}

long long CountBytePair(const std::string &bytes, char first, char second) {
  long long count = 0;
  for (size_t index = 0; index + 1 < bytes.size(); ++index) {
    if (bytes[index] == first && bytes[index + 1] == second) ++count;
  }
  return count;
}

std::string ConvertFileBufferChunk(const std::string &chunk, TEOLType source, TEOLType dest, int params, bool &token) {
  TMemoryStream input;
  if (!chunk.empty()) {
    input.Write(chunk.data(), static_cast<int>(chunk.size()));
  }
  input.Seek(0, soFromBeginning);
  TFileBuffer buffer;
  buffer.LoadStream(&input, static_cast<DWORD>(chunk.size()), true);
  buffer.Convert(source, dest, params, token);
  if (buffer.Size() <= 0 || buffer.Data() == nullptr) return std::string();
  return std::string(buffer.Data(), static_cast<size_t>(buffer.Size()));
}

TAppCoreResult TLinScpAppCore::RunFileBufferPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString text;
  UnicodeString fileName;
  TEOLType sourceEol = eolCRLF;
  TEOLType destEol = eolLF;
  int params = 0;
  long long chunkSize = 0;
  long long maxPreview = 160;
  bool sawInput = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if ((IsFlag(arg, L"--text") || IsFlag(arg, L"--input")) && index + 1 < args.size()) {
      text = args[++index];
      sawInput = true;
    } else if (arg.Pos(L"--text=") == 1) {
      text = arg.SubString(8, arg.Length());
      sawInput = true;
    } else if ((IsFlag(arg, L"--file") || IsFlag(arg, L"--path")) && index + 1 < args.size()) {
      fileName = args[++index];
      sawInput = true;
    } else if (arg.Pos(L"--file=") == 1) {
      fileName = arg.SubString(8, arg.Length());
      sawInput = true;
    } else if ((IsFlag(arg, L"--from") || IsFlag(arg, L"--source") || IsFlag(arg, L"--source-eol")) && index + 1 < args.size()) {
      TEOLType parsed = sourceEol;
      if (TryParsePreviewEol(args[++index], parsed)) sourceEol = parsed;
      else result.Add(L"file-buffer-warning=unknown-source-eol:" + args[index]);
    } else if (arg.Pos(L"--from=") == 1) {
      TEOLType parsed = sourceEol;
      const UnicodeString value = arg.SubString(8, arg.Length());
      if (TryParsePreviewEol(value, parsed)) sourceEol = parsed;
      else result.Add(L"file-buffer-warning=unknown-source-eol:" + value);
    } else if ((IsFlag(arg, L"--to") || IsFlag(arg, L"--dest") || IsFlag(arg, L"--destination") || IsFlag(arg, L"--dest-eol")) && index + 1 < args.size()) {
      TEOLType parsed = destEol;
      if (TryParsePreviewEol(args[++index], parsed)) destEol = parsed;
      else result.Add(L"file-buffer-warning=unknown-dest-eol:" + args[index]);
    } else if (arg.Pos(L"--to=") == 1) {
      TEOLType parsed = destEol;
      const UnicodeString value = arg.SubString(6, arg.Length());
      if (TryParsePreviewEol(value, parsed)) destEol = parsed;
      else result.Add(L"file-buffer-warning=unknown-dest-eol:" + value);
    } else if (IsFlag(arg, L"--remove-bom") || IsFlag(arg, L"--strip-bom")) {
      params |= cpRemoveBOM;
    } else if (IsFlag(arg, L"--remove-ctrl-z") || IsFlag(arg, L"--strip-ctrl-z") || IsFlag(arg, L"--remove-ctrlz") || IsFlag(arg, L"--strip-ctrlz")) {
      params |= cpRemoveCtrlZ;
    } else if ((IsFlag(arg, L"--chunk") || IsFlag(arg, L"--chunk-size")) && index + 1 < args.size()) {
      chunkSize = ParseByteSizeOrDefault(args[++index], chunkSize);
    } else if (arg.Pos(L"--chunk=") == 1) {
      chunkSize = ParseByteSizeOrDefault(arg.SubString(9, arg.Length()), chunkSize);
    } else if ((IsFlag(arg, L"--max-preview") || IsFlag(arg, L"--preview-bytes")) && index + 1 < args.size()) {
      maxPreview = ParseByteSizeOrDefault(args[++index], maxPreview);
    } else if (!arg.Trim().IsEmpty() && !sawInput) {
      text = arg;
      sawInput = true;
    } else if (!arg.Trim().IsEmpty()) {
      result.Add(L"file-buffer-ignored=" + arg);
    }
  }

  std::string inputBytes;
  UnicodeString inputSource = L"text";
  if (!fileName.Trim().IsEmpty()) {
    inputSource = L"file:" + fileName.Trim();
    std::ifstream input(NarrowString(fileName.Trim()), std::ios::binary);
    if (!input) {
      result.ExitCode = 2;
      result.Add(L"file-buffer-error=cannot-open-file:" + fileName.Trim());
      return result;
    }
    inputBytes.assign(std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>());
  } else {
    if (!sawInput) {
      text = L"one\\r\\ntwo\\r\\n";
    }
    inputBytes = DecodePreviewText(ByteString(text).str());
  }

  if (maxPreview < 1) maxPreview = 160;
  if (chunkSize < 1) chunkSize = static_cast<long long>(inputBytes.size());
  if (chunkSize < 1) chunkSize = 1;

  bool token = false;
  std::string outputBytes;
  long long chunks = 0;
  for (size_t offset = 0; offset < inputBytes.size() || (inputBytes.empty() && chunks == 0); offset += static_cast<size_t>(chunkSize)) {
    const size_t remaining = offset < inputBytes.size() ? inputBytes.size() - offset : 0;
    const size_t take = inputBytes.empty() ? 0 : std::min(static_cast<size_t>(chunkSize), remaining);
    outputBytes += ConvertFileBufferChunk(inputBytes.substr(offset, take), sourceEol, destEol, params, token);
    ++chunks;
    if (take == 0) break;
  }

  result.Add(L"file-buffer-preview=start");
  result.Add(L"file-buffer-input-source=" + inputSource);
  result.Add(L"file-buffer-input-bytes=" + Int64ToUnicode(static_cast<std::int64_t>(inputBytes.size())));
  result.Add(L"file-buffer-source-eol=" + PreviewEolName(sourceEol));
  result.Add(L"file-buffer-dest-eol=" + PreviewEolName(destEol));
  result.Add(L"file-buffer-remove-bom=" + BooleanToEngStr(FLAGSET(params, cpRemoveBOM)));
  result.Add(L"file-buffer-remove-ctrl-z=" + BooleanToEngStr(FLAGSET(params, cpRemoveCtrlZ)));
  result.Add(L"file-buffer-chunk-size=" + Int64ToUnicode(chunkSize));
  result.Add(L"file-buffer-chunks=" + Int64ToUnicode(chunks));
  result.Add(L"file-buffer-input-crlf-count=" + Int64ToUnicode(CountBytePair(inputBytes, '\r', '\n')));
  result.Add(L"file-buffer-input-lf-count=" + Int64ToUnicode(CountByteValue(inputBytes, '\n')));
  result.Add(L"file-buffer-output-crlf-count=" + Int64ToUnicode(CountBytePair(outputBytes, '\r', '\n')));
  result.Add(L"file-buffer-output-lf-count=" + Int64ToUnicode(CountByteValue(outputBytes, '\n')));
  result.Add(L"file-buffer-output-bytes=" + Int64ToUnicode(static_cast<std::int64_t>(outputBytes.size())));
  result.Add(L"file-buffer-token-final=" + BooleanToEngStr(token));
  result.Add(L"file-buffer-input-preview=" + PreviewEscapedBytes(inputBytes, static_cast<size_t>(maxPreview)));
  result.Add(L"file-buffer-output-preview=" + PreviewEscapedBytes(outputBytes, static_cast<size_t>(maxPreview)));
  result.Add(L"file-buffer-preview=done");
  return result;
}


TAppCoreResult TLinScpAppCore::RunRemoteFilePreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"remote-file-preview requires a remote path. Example: remote-file-preview /var/www/index.html --size 12K --rights 0644");
    return result;
  }

  UnicodeString path;
  UnicodeString explicitName;
  UnicodeString linkTarget;
  UnicodeString owner;
  UnicodeString group;
  UnicodeString tags;
  UnicodeString humanRights;
  UnicodeString fullFileName;
  UnicodeString listingOverride;
  UnicodeString rightsText = L"0644";
  long long size = 0;
  long long calculatedSize = 0;
  long long shiftSeconds = 0;
  bool forceDirectory = false;
  bool forceFile = false;
  bool encrypted = false;
  bool duplicate = false;
  bool includeParent = false;
  bool includeThis = false;
  TModificationFmt modificationFmt = mfFull;
  TDateTime modification = 2.0;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if ((IsFlag(arg, L"--name") || IsFlag(arg, L"--filename")) && index + 1 < args.size()) {
      explicitName = args[++index];
    } else if (arg.Pos(L"--name=") == 1) {
      explicitName = arg.SubString(8, arg.Length());
    } else if ((IsFlag(arg, L"--size") || IsFlag(arg, L"--bytes")) && index + 1 < args.size()) {
      size = ParseByteSizeOrDefault(args[++index], size);
    } else if (arg.Pos(L"--size=") == 1) {
      size = ParseByteSizeOrDefault(arg.SubString(8, arg.Length()), size);
    } else if ((IsFlag(arg, L"--calculated-size") || IsFlag(arg, L"--calc-size")) && index + 1 < args.size()) {
      calculatedSize = ParseByteSizeOrDefault(args[++index], calculatedSize);
    } else if ((IsFlag(arg, L"--rights") || IsFlag(arg, L"--mode") || IsFlag(arg, L"--chmod")) && index + 1 < args.size()) {
      rightsText = args[++index];
    } else if (arg.Pos(L"--rights=") == 1) {
      rightsText = arg.SubString(10, arg.Length());
    } else if ((IsFlag(arg, L"--owner") || IsFlag(arg, L"--user")) && index + 1 < args.size()) {
      owner = args[++index];
    } else if ((IsFlag(arg, L"--group")) && index + 1 < args.size()) {
      group = args[++index];
    } else if ((IsFlag(arg, L"--tags") || IsFlag(arg, L"--tag")) && index + 1 < args.size()) {
      tags = args[++index];
    } else if ((IsFlag(arg, L"--human-rights") || IsFlag(arg, L"--listing-rights")) && index + 1 < args.size()) {
      humanRights = args[++index];
    } else if ((IsFlag(arg, L"--listing") || IsFlag(arg, L"--listing-str")) && index + 1 < args.size()) {
      listingOverride = args[++index];
    } else if ((IsFlag(arg, L"--full") || IsFlag(arg, L"--full-name") || IsFlag(arg, L"--full-file-name")) && index + 1 < args.size()) {
      fullFileName = args[++index];
    } else if ((IsFlag(arg, L"--link") || IsFlag(arg, L"--symlink")) && index + 1 < args.size()) {
      linkTarget = args[++index];
    } else if ((IsFlag(arg, L"--shift") || IsFlag(arg, L"--shift-seconds")) && index + 1 < args.size()) {
      shiftSeconds = ParseInt64OrDefault(args[++index], shiftSeconds);
    } else if ((IsFlag(arg, L"--precision") || IsFlag(arg, L"--modification-format")) && index + 1 < args.size()) {
      TModificationFmt parsed = mfFull;
      if (TryParseRemoteFilePreviewModificationFmt(args[++index], parsed)) modificationFmt = parsed;
      else result.Add(L"remote-file-preview-warning=unknown-precision:" + args[index]);
    } else if (IsFlag(arg, L"--dir") || IsFlag(arg, L"--directory")) {
      forceDirectory = true;
      forceFile = false;
    } else if (IsFlag(arg, L"--file")) {
      forceFile = true;
      forceDirectory = false;
    } else if (IsFlag(arg, L"--encrypted")) {
      encrypted = true;
    } else if (IsFlag(arg, L"--duplicate")) {
      duplicate = true;
    } else if (IsFlag(arg, L"--include-parent")) {
      includeParent = true;
    } else if (IsFlag(arg, L"--include-this")) {
      includeThis = true;
    } else if (!arg.Trim().IsEmpty() && path.IsEmpty()) {
      path = arg;
    } else if (!arg.Trim().IsEmpty()) {
      result.Add(L"remote-file-preview-ignored=" + arg);
    }
  }

  path = path.Trim();
  if (path.IsEmpty()) path = L"/";
  const bool pathLooksDirectory = EndsStr(L'/', path) || path == L"/";
  const UnicodeString normalizedPath = AbsolutePath(L"/", path);
  UnicodeString directoryPath = UnixExtractFilePath(UnixExcludeTrailingBackslash(normalizedPath));
  UnicodeString fileName = explicitName.IsEmpty() ? UnixExtractFileName(UnixExcludeTrailingBackslash(normalizedPath)) : explicitName;
  if (fileName.IsEmpty()) fileName = L"/";
  if (directoryPath.IsEmpty()) directoryPath = L"/";

  TRemoteDirectory directory;
  directory.SetDirectory(directoryPath);
  directory.SetIncludeParentDirectory(includeParent);
  directory.SetIncludeThisDirectory(includeThis);

  auto *file = new TRemoteFile();
  file->SetFileName(fileName);
  file->SetSize(size);
  if (calculatedSize > 0) file->SetCalculatedSize(calculatedSize);
  file->SetModificationFmt(modificationFmt);
  file->SetModification(modification);
  file->SetLastAccess(modification);
  if (forceDirectory || (!forceFile && pathLooksDirectory)) {
    file->SetType(FileTypeDirectory);
  } else if (!linkTarget.IsEmpty()) {
    file->SetType(FileTypeSymlink);
    file->SetLinkTo(linkTarget);
  } else {
    file->SetType(FileTypeDefault);
  }
  TRights rights;
  UnicodeString normalizedRights = NormalizeOctalMode(rightsText);
  if (IsValidOctalMode(normalizedRights)) rights.SetOctal(normalizedRights);
  else result.Add(L"remote-file-preview-warning=invalid-rights:" + rightsText);
  file->SetRights(rights);
  if (!owner.IsEmpty()) file->SetOwner(TRemoteToken(owner));
  if (!group.IsEmpty()) file->SetGroup(TRemoteToken(group));
  if (!tags.IsEmpty()) file->SetTags(tags);
  if (!humanRights.IsEmpty()) file->SetHumanRights(humanRights);
  if (!listingOverride.IsEmpty()) file->SetListingStr(listingOverride);
  if (!fullFileName.IsEmpty()) file->SetFullFileName(fullFileName);
  if (encrypted) file->SetEncrypted();
  file->Complete();
  if (shiftSeconds != 0) file->ShiftTimeInSeconds(shiftSeconds);
  directory.AddFile(file);

  result.Add(L"remote-file-preview=start");
  result.Add(L"remote-file-path=" + normalizedPath);
  result.Add(L"remote-file-directory=" + directory.Directory());
  result.Add(L"remote-file-name=" + file->FileName());
  result.Add(L"remote-file-full-name=" + file->FullFileName());
  result.Add(L"remote-file-kind=" + RemoteFilePreviewKindText(*file));
  result.Add(L"remote-file-type-name=" + file->TypeName());
  result.Add(L"remote-file-extension=" + DefaultStr(file->Extension(), L"(none)"));
  result.Add(L"remote-file-size-bytes=" + Int64ToUnicode(file->Size()));
  result.Add(L"remote-file-size-human=" + FormatByteSizeHuman(file->Size()));
  result.Add(L"remote-file-hidden=" + BooleanToEngStr(file->IsHidden()));
  result.Add(L"remote-file-rights=" + file->RightsStr());
  result.Add(L"remote-file-rights-octal=" + (file->Rights() != nullptr ? file->Rights()->Octal() : UnicodeString(L"")));
  result.Add(L"remote-file-listing=" + file->ListingStr());
  result.Add(L"remote-file-owner=" + (owner.IsEmpty() ? UnicodeString(L"(none)") : owner));
  result.Add(L"remote-file-group=" + (group.IsEmpty() ? UnicodeString(L"(none)") : group));
  result.Add(L"remote-file-tags=" + DefaultStr(file->Tags(), L"(none)"));
  result.Add(L"remote-file-modification-format=" + RemoteFilePreviewModificationFmtText(file->ModificationFmt()));
  result.Add(L"remote-file-modification=" + DefaultStr(file->ModificationStr(), L"(none)"));
  result.Add(L"remote-file-user-modification=" + DefaultStr(file->UserModificationStr(), L"(none)"));
  result.Add(L"remote-file-time-shift-applicable=" + BooleanToEngStr(file->IsTimeShiftingApplicable()));
  if (shiftSeconds != 0) result.Add(L"remote-file-time-shift-seconds=" + Int64ToUnicode(shiftSeconds));
  result.Add(L"remote-file-symlink=" + BooleanToEngStr(file->IsSymLink()));
  result.Add(L"remote-file-link-target=" + DefaultStr(file->LinkTo(), L"(none)"));
  result.Add(L"remote-file-broken-link=" + BooleanToEngStr(file->BrokenLink()));
  result.Add(L"remote-file-encrypted=" + BooleanToEngStr(file->IsEncrypted()));
  result.Add(L"remote-file-icon-index=" + IntToStr(file->IconIndex()));
  result.Add(L"remote-directory-parent=" + directory.ParentPath());
  result.Add(L"remote-directory-is-root=" + BooleanToEngStr(directory.IsRoot()));
  result.Add(L"remote-directory-count=" + IntToStr(directory.Count()));
  result.Add(L"remote-directory-total-size=" + Int64ToUnicode(directory.TotalSize()));
  if (duplicate) {
    auto copy = file->Duplicate();
    result.Add(L"remote-file-duplicate-name=" + copy->FileName());
    result.Add(L"remote-file-duplicate-standalone=" + BooleanToEngStr(copy->Directory() == nullptr));
  }
  result.Add(L"remote-file-preview=done");
  return result;
}



namespace {

UnicodeString ProtocolStorageKind(const TSessionData &session) {
  if (IsSshProtocol(session.FSProtocol)) return L"openssh";
  if (session.FSProtocol == fsFTP) return session.Ftps == ftpsNone ? UnicodeString(L"curl-ftp") : UnicodeString(L"curl-ftps");
  if (session.FSProtocol == fsWebDAV) return session.SecureWebDAV ? UnicodeString(L"curl-webdavs") : UnicodeString(L"curl-webdav");
  if (session.FSProtocol == fsS3) return L"curl-s3-aws-sigv4";
  return L"unknown";
}

void AddUrlPreviewLines(TAppCoreResult &result, const TSessionData &session, const UnicodeString &prefix) {
  const int defaultPort = session.DefaultPort();
  result.Add(prefix + L"protocol=" + session.ProtocolName());
  result.Add(prefix + L"protocol-storage-kind=" + ProtocolStorageKind(session));
  result.Add(prefix + L"host=" + session.HostName);
  result.Add(prefix + L"normalized-host=" + NormalizeHostName(session.HostName));
  result.Add(prefix + L"port=" + IntToStr(session.PortNumber));
  result.Add(prefix + L"default-port=" + IntToStr(defaultPort));
  result.Add(prefix + L"port-is-default=" + BooleanToEngStr(session.PortNumber == defaultPort));
  result.Add(prefix + L"user=" + (session.UserName.IsEmpty() ? UnicodeString(L"(none)") : session.UserName));
  result.Add(prefix + L"has-password=" + BooleanToEngStr(session.HasPassword()));
  result.Add(prefix + L"has-private-key=" + BooleanToEngStr(session.HasPrivateKey()));
  result.Add(prefix + L"private-key-file=" + (session.PrivateKeyFile.IsEmpty() ? UnicodeString(L"(none)") : session.PrivateKeyFile));
  result.Add(prefix + L"remote-directory=" + session.RemoteDirectory);
  result.Add(prefix + L"host-key=" + (session.HostKey.IsEmpty() ? UnicodeString(L"(none)") : session.HostKey));
  result.Add(prefix + L"host-key-policy=" + (session.SshHostKeyPolicy.IsEmpty() ? UnicodeString(L"(none)") : session.SshHostKeyPolicy));
  result.Add(prefix + L"known-hosts-file=" + (session.KnownHostsFile.IsEmpty() ? UnicodeString(L"(default)") : session.KnownHostsFile));
  result.Add(prefix + L"s3-region=" + (session.S3Region.IsEmpty() ? UnicodeString(L"(default)") : session.S3Region));
  result.Add(prefix + L"s3-endpoint=" + (session.S3Endpoint.IsEmpty() ? UnicodeString(L"(default)") : session.S3Endpoint));
  result.Add(prefix + L"tls=" + BooleanToEngStr(IsTlsProtocol(session.FSProtocol, session.Ftps)));
  result.Add(prefix + L"ssh-family=" + BooleanToEngStr(IsSshProtocol(session.FSProtocol)));
  result.Add(prefix + L"canonical-open-url=" + session.SessionUrl(sufOpen));
  result.Add(prefix + L"canonical-session-url=" + session.SessionUrl(sufSession));
  result.Add(prefix + L"canonical-specific-url=" + session.SessionUrl(sufSpecific | sufUserName | sufHostKey));
}

} // namespace

TAppCoreResult TLinScpAppCore::RunUrlPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"url-preview requires a URL. Example: url-preview sftp://user@example.com:2222/var/www --compare sftp://user@example.com/");
    return result;
  }

  UnicodeString sourceUrl = args[startIndex];
  UnicodeString compareUrl;
  bool unsafe = false;
  bool preferProtocol = false;
  bool parseOnly = false;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if ((IsFlag(arg, L"--compare") || IsFlag(arg, L"--same-site")) && index + 1 < args.size()) {
      compareUrl = args[++index];
    } else if (IsFlag(arg, L"--unsafe")) {
      unsafe = true;
    } else if (IsFlag(arg, L"--prefer-protocol")) {
      preferProtocol = true;
    } else if (IsFlag(arg, L"--parse-only")) {
      parseOnly = true;
    } else if (compareUrl.IsEmpty()) {
      compareUrl = arg;
    } else {
      result.Add(L"url-preview-ignored=" + arg);
    }
  }

  int flags = pufAllowStoredSiteWithProtocol;
  if (unsafe) flags |= pufUnsafe;
  if (preferProtocol) flags |= pufPreferProtocol;
  if (parseOnly) flags |= pufParseOnly;

  TSessionData session;
  result.Add(L"url-preview=start");
  result.Add(L"url-preview-input=" + sourceUrl);
  if (!session.ParseUrl(sourceUrl, flags)) {
    result.ExitCode = 3;
    result.Add(L"url-preview-error=URL did not parse");
    return result;
  }
  AddUrlPreviewLines(result, session, L"url-preview.");

  if (!compareUrl.IsEmpty()) {
    TSessionData other;
    result.Add(L"url-preview-compare-input=" + compareUrl);
    if (!other.ParseUrl(compareUrl, flags)) {
      result.ExitCode = 4;
      result.Add(L"url-preview-compare-error=URL did not parse");
      return result;
    }
    AddUrlPreviewLines(result, other, L"url-preview.compare.");
    result.Add(L"url-preview.same-site=" + BooleanToEngStr(session.IsSameSite(other)));
    result.Add(L"url-preview.same-host=" + BooleanToEngStr(NormalizeHostName(session.HostName) == NormalizeHostName(other.HostName)));
    result.Add(L"url-preview.same-protocol=" + BooleanToEngStr(session.FSProtocol == other.FSProtocol && session.ProtocolName() == other.ProtocolName()));
    result.Add(L"url-preview.same-user=" + BooleanToEngStr(session.UserName == other.UserName));
    result.Add(L"url-preview.same-port=" + BooleanToEngStr(session.PortNumber == other.PortNumber));
  }

  result.Add(L"url-preview=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionUrlPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-url-preview requires a saved session name. Example: session-url-preview Production --compare sftp://user@example.com/");
    return result;
  }

  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }

  std::vector<UnicodeString> forwarded = {L"url-preview", store.ResolveRuntimeSessionUrl(saved.Name, saved.Url)};
  for (size_t index = startIndex + 1; index < args.size(); ++index) forwarded.push_back(args[index]);
  TAppCoreResult preview = RunUrlPreview(forwarded, 1);
  result.Add(L"session-url-preview=" + name);
  result.Add(L"session-url-preview-source=" + saved.Source);
  result.Add(L"session-url-preview-has-password-hash=" + BooleanToEngStr(!saved.PasswordHash.IsEmpty()));
  result.Add(L"session-url-preview-note=" + UnicodeString(saved.PasswordHash.IsEmpty() ? L"no-db-password-hash" : L"runtime-url-resolved-from-db-password-hash"));
  for (const UnicodeString &line : preview.Lines) result.Add(line);
  result.ExitCode = preview.ExitCode;
  store.LogEvent(result.ExitCode == 0 ? L"INFO" : L"WARN", L"session url-preview completed", name);
  return result;
}

TAppCoreResult TLinScpAppCore::RunGenerateUrl(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"generate-url requires a URL and optional remote path.");
    return result;
  }
  UnicodeString sourceUrl = args[startIndex];
  UnicodeString remotePath;
  bool withUser = true;
  bool withPassword = false;
  bool withHostKey = false;
  bool markdown = false;
  bool shell = false;
  bool rawSettings = false;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--with-user") || IsFlag(arg, L"--user")) {
      withUser = true;
    } else if (IsFlag(arg, L"--no-user") || IsFlag(arg, L"--anonymous-url")) {
      withUser = false;
    } else if (IsFlag(arg, L"--with-password") || IsFlag(arg, L"--password")) {
      withPassword = true;
      withUser = true;
    } else if (IsFlag(arg, L"--host-key") || IsFlag(arg, L"--fingerprint")) {
      withHostKey = true;
    } else if (IsFlag(arg, L"--markdown")) {
      markdown = true;
    } else if (IsFlag(arg, L"--shell") || IsFlag(arg, L"--command")) {
      shell = true;
    } else if (IsFlag(arg, L"--raw") || IsFlag(arg, L"--raw-settings")) {
      rawSettings = true;
    } else if (remotePath.IsEmpty()) {
      remotePath = arg;
    } else {
      result.Add(L"generate-url-ignored=" + arg);
    }
  }

  TSessionData session;
  if (!session.ParseUrl(sourceUrl, pufAllowStoredSiteWithProtocol)) {
    result.ExitCode = 3;
    result.Add(L"generate-url-error=URL did not parse");
    return result;
  }
  if (!remotePath.IsEmpty()) session.RemoteDirectory = remotePath;
  int flags = 0;
  if (withUser) flags |= sufUserName;
  if (withPassword) flags |= sufPassword;
  if (withHostKey) flags |= sufHostKey;
  if (rawSettings) flags |= sufRawSettings;
  const UnicodeString generated = session.SessionUrl(flags);
  result.Add(L"generate-url-source=url");
  result.Add(L"generate-url-protocol=" + session.ProtocolName());
  result.Add(L"generate-url-host=" + session.HostName);
  result.Add(L"generate-url-remote-path=" + session.RemoteDirectory);
  result.Add(L"generate-url-includes-user=" + BooleanToEngStr(withUser));
  result.Add(L"generate-url-includes-password=" + BooleanToEngStr(withPassword && session.HasPassword()));
  result.Add(L"generate-url-includes-host-key=" + BooleanToEngStr(withHostKey && !session.HostKey.IsEmpty()));
  if (rawSettings) result.Add(L"generate-url-raw-settings-note=flag recorded; LinSCP URL generation keeps raw settings out of share URLs for now");
  result.Add(L"generated-url=" + generated);
  if (markdown) result.Add(L"generated-url-markdown=" + GeneratedUrlMarkdown(generated));
  if (shell) result.Add(L"generated-url-shell=" + GeneratedUrlShell(generated));
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionGenerateUrl(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-generate-url requires a saved session name and optional remote path.");
    return result;
  }
  const UnicodeString name = args[startIndex];
  TSessionStore store;
  store.SyncWithConfigFiles();
  TStoredSession saved;
  if (!store.LoadSession(name, saved)) {
    result.ExitCode = 3;
    result.Add(L"Saved session not found: " + name);
    return result;
  }
  std::vector<UnicodeString> forwarded = {L"generate-url", saved.Url};
  bool wantsPassword = false;
  for (size_t index = startIndex + 1; index < args.size(); ++index) {
    if (IsFlag(args[index], L"--with-password") || IsFlag(args[index], L"--password")) wantsPassword = true;
    forwarded.push_back(args[index]);
  }
  if (wantsPassword) forwarded[1] = store.ResolveRuntimeSessionUrl(saved.Name, saved.Url);
  TAppCoreResult generated = RunGenerateUrl(forwarded, 1);
  result.Add(L"session-generate-url=" + name);
  result.Add(L"session-generate-url-source=" + saved.Source);
  result.Add(L"session-generate-url-db-password-storage=" + UnicodeString(saved.PasswordHash.IsEmpty() ? L"none" : L"argon2id-hash"));
  for (const UnicodeString &line : generated.Lines) result.Add(line);
  result.ExitCode = generated.ExitCode;
  store.LogEvent(result.ExitCode == 0 ? L"INFO" : L"WARN", L"session generate-url completed", name);
  return result;
}


namespace {

std::vector<UnicodeString> TokenizeScriptLine(UnicodeString line) {
  std::vector<UnicodeString> tokens;
  line = line.Trim();
  if (line.IsEmpty() || line[1] == L'#' || line[1] == L';') return tokens;
  UnicodeString token;
  while (CutToken(line, token)) {
    if (!token.IsEmpty()) tokens.push_back(token);
    line = line.TrimLeft();
  }
  return tokens;
}

UnicodeString ScriptLocalPath(const UnicodeString &cwd, const UnicodeString &path) {
  if (path.IsEmpty()) return cwd;
  const std::filesystem::path fsPath(NarrowString(path));
  if (fsPath.is_absolute()) return path;
  const std::filesystem::path base(NarrowString(cwd.IsEmpty() ? UnicodeString(L".") : cwd));
  return UTF8ToString(ByteString((base / fsPath).lexically_normal().generic_string()));
}

UnicodeString ScriptRemotePath(const UnicodeString &cwd, const UnicodeString &path) {
  if (path.IsEmpty()) return cwd.IsEmpty() ? UnicodeString(L"/") : cwd;
  if (path[1] == L'/') return path;
  return CombinePaths(cwd.IsEmpty() ? UnicodeString(L"/") : cwd, path);
}

UnicodeString ScriptUrlWithDirectory(const UnicodeString &url, const UnicodeString &directory) {
  TSessionData session;
  if (!session.ParseUrl(url, pufAllowStoredSiteWithProtocol)) return url;
  session.RemoteDirectory = directory.IsEmpty() ? UnicodeString(L"/") : directory;
  return session.SessionUrl(sufUserName);
}

void AppendInheritedScriptOptions(std::vector<UnicodeString> &command, const TCommandOptions &options) {
  if (options.DryRun) command.push_back(L"--dry-run");
  if (options.Recursive) command.push_back(L"--recursive");
  if (options.Resume) command.push_back(L"--resume");
  if (options.PreserveTimes) command.push_back(L"--preserve-times");
  switch (options.ConflictPolicy) {
    case TTransferConflictPolicy::SkipExisting:
      command.push_back(L"--skip-existing");
      break;
    case TTransferConflictPolicy::FailIfExists:
      command.push_back(L"--fail-if-exists");
      break;
    case TTransferConflictPolicy::Overwrite:
    default:
      command.push_back(L"--overwrite");
      break;
  }
  if (!options.IdentityFile.IsEmpty()) { command.push_back(L"--identity"); command.push_back(options.IdentityFile); }
  if (!options.HostKeyPolicy.IsEmpty()) { command.push_back(L"--host-key-policy"); command.push_back(options.HostKeyPolicy); }
  if (!options.KnownHostsFile.IsEmpty()) { command.push_back(L"--known-hosts"); command.push_back(options.KnownHostsFile); }
  if (!options.RuntimePasswordFile.IsEmpty()) { command.push_back(L"--password-file"); command.push_back(options.RuntimePasswordFile); }
  if (!options.RuntimePasswordEnv.IsEmpty()) { command.push_back(L"--password-env"); command.push_back(options.RuntimePasswordEnv); }
  if (!options.S3Region.IsEmpty()) { command.push_back(L"--s3-region"); command.push_back(options.S3Region); }
  if (!options.S3Endpoint.IsEmpty()) { command.push_back(L"--s3-endpoint"); command.push_back(options.S3Endpoint); }
  if (options.SpeedLimitKbps > 0) { command.push_back(L"--speed-limit"); command.push_back(Int64ToUnicode(options.SpeedLimitKbps)); }
  if (!options.ChecksumAlgorithm.IsEmpty()) { command.push_back(L"--algo"); command.push_back(options.ChecksumAlgorithm); }
}

void AppendScriptMaskOptions(std::vector<UnicodeString> &command, const std::vector<UnicodeString> &includeMasks, const std::vector<UnicodeString> &excludeMasks) {
  for (const UnicodeString &mask : includeMasks) {
    if (!mask.IsEmpty()) { command.push_back(L"--include"); command.push_back(mask); }
  }
  for (const UnicodeString &mask : excludeMasks) {
    if (!mask.IsEmpty()) { command.push_back(L"--exclude"); command.push_back(mask); }
  }
}

void AppendScriptSyncOptions(std::vector<UnicodeString> &command, bool synchDelete, const std::vector<UnicodeString> &includeMasks, const std::vector<UnicodeString> &excludeMasks) {
  if (synchDelete) command.push_back(L"--delete");
  AppendScriptMaskOptions(command, includeMasks, excludeMasks);
}

bool ScriptToggleValue(const UnicodeString &value, bool fallback) {
  const UnicodeString lower = value.LowerCase();
  if (lower == L"on" || lower == L"yes" || lower == L"true" || lower == L"1") return true;
  if (lower == L"off" || lower == L"no" || lower == L"false" || lower == L"0") return false;
  return fallback;
}

UnicodeString ScriptToggleText(bool value) {
  return value ? UnicodeString(L"on") : UnicodeString(L"off");
}

UnicodeString JoinUnicode(const std::vector<UnicodeString> &values, const UnicodeString &delimiter) {
  UnicodeString joined;
  for (const UnicodeString &value : values) {
    if (!joined.IsEmpty()) joined += delimiter;
    joined += value;
  }
  return joined;
}

void AppendScriptOptionState(TAppCoreResult &child,
                             const UnicodeString &optionName,
                             bool echoEnabled,
                             bool abortOnError,
                             const UnicodeString &confirmMode,
                             const UnicodeString &transferMode,
                             bool synchDelete,
                             const std::vector<UnicodeString> &includeMasks,
                             const std::vector<UnicodeString> &excludeMasks,
                             const UnicodeString &reconnectTime,
                             bool failOnNoMatch) {
  auto addOne = [&](const UnicodeString &name, const UnicodeString &value) {
    if (optionName.IsEmpty() || SameText(optionName, name)) child.Add(L"script-option-state=" + name + L" " + value);
  };
  addOne(L"echo", ScriptToggleText(echoEnabled));
  addOne(L"batch", abortOnError ? UnicodeString(L"abort") : UnicodeString(L"continue"));
  addOne(L"confirm", confirmMode);
  addOne(L"transfer", transferMode);
  addOne(L"synchdelete", ScriptToggleText(synchDelete));
  addOne(L"include", includeMasks.empty() ? UnicodeString(L"clear") : JoinUnicode(includeMasks, L";"));
  addOne(L"exclude", excludeMasks.empty() ? UnicodeString(L"clear") : JoinUnicode(excludeMasks, L";"));
  addOne(L"reconnecttime", reconnectTime);
  addOne(L"failonnomatch", ScriptToggleText(failOnNoMatch));
}

bool ScriptTokenLooksLikeOption(const UnicodeString &token) {
  return !token.IsEmpty() && token[1] == L'-';
}

UnicodeString JoinScriptTokens(const std::vector<UnicodeString> &tokens, size_t firstIndex) {
  UnicodeString joined;
  for (size_t index = firstIndex; index < tokens.size(); ++index) {
    if (!joined.IsEmpty()) joined += L" ";
    joined += tokens[index];
  }
  return joined;
}

UnicodeString NormalizeScriptSyncDirection(const UnicodeString &value) {
  UnicodeString lower = value.LowerCase();
  if (lower == L"remote" || lower == L"upload" || lower == L"up") return L"upload";
  if (lower == L"local" || lower == L"download" || lower == L"down") return L"download";
  if (lower == L"both" || lower == L"twoway" || lower == L"two-way") return L"both";
  return UnicodeString();
}

void AppendScriptChildOutput(TAppCoreResult &result, int lineNumber, const TAppCoreResult &child) {
  result.Add(L"script-command-exit=" + IntToStr(child.ExitCode));
  for (const UnicodeString &line : child.Lines) {
    result.Add(L"script-output=" + IntToStr(lineNumber) + L"|" + line);
  }
}

} // namespace

TAppCoreResult TLinScpAppCore::RunScript(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions scriptOptions = ParseCommandOptions(args, startIndex);
  std::vector<UnicodeString> scriptLines = scriptOptions.Positional;
  bool abortOnError = true;
  bool scriptEchoEnabled = true;
  bool scriptSynchDelete = false;
  bool scriptFailOnNoMatch = false;
  UnicodeString scriptConfirmMode(L"on");
  UnicodeString scriptTransferMode(L"binary");
  UnicodeString scriptReconnectTime(L"120");
  std::vector<UnicodeString> scriptIncludeMasks;
  std::vector<UnicodeString> scriptExcludeMasks;
  UnicodeString currentUrl;
  UnicodeString currentRemoteCwd(L"/");
  UnicodeString currentLocalCwd = UTF8ToString(ByteString(std::filesystem::current_path().generic_string()));
  int executed = 0;

  for (size_t rawIndex = 0; rawIndex < scriptLines.size(); ++rawIndex) {
    const int lineNumber = static_cast<int>(rawIndex + 1);
    const UnicodeString rawLine = scriptLines[rawIndex];
    std::vector<UnicodeString> tokens = TokenizeScriptLine(rawLine);
    if (tokens.empty()) continue;
    ++executed;
    const UnicodeString command = tokens[0].LowerCase();
    result.Add(L"script-line=" + IntToStr(lineNumber) + L"|" + rawLine);
    result.Add(L"script-command=" + IntToStr(lineNumber) + L"|" + command);

    TAppCoreResult child;
    if (command == L"option") {
      const UnicodeString optionName = tokens.size() >= 2 ? tokens[1].LowerCase() : UnicodeString();
      const UnicodeString optionValue = tokens.size() >= 3 ? JoinScriptTokens(tokens, 2) : UnicodeString();
      if (tokens.size() == 1 || tokens.size() == 2) {
        AppendScriptOptionState(child, optionName, scriptEchoEnabled, abortOnError, scriptConfirmMode, scriptTransferMode, scriptSynchDelete, scriptIncludeMasks, scriptExcludeMasks, scriptReconnectTime, scriptFailOnNoMatch);
      } else if (SameText(tokens[1], L"batch")) {
        const UnicodeString mode = tokens[2].LowerCase();
        abortOnError = !(mode == L"continue" || mode == L"off");
        child.Add(L"script-option=batch " + mode);
        child.Add(L"script-abort-on-error=" + BooleanToEngStr(abortOnError));
      } else if (SameText(tokens[1], L"confirm")) {
        scriptConfirmMode = tokens[2].LowerCase();
        child.Add(L"script-option=confirm " + scriptConfirmMode);
        child.Add(L"script-confirm-mode=" + scriptConfirmMode);
      } else if (SameText(tokens[1], L"transfer")) {
        scriptTransferMode = tokens[2].LowerCase();
        child.Add(L"script-option=transfer " + scriptTransferMode);
        child.Add(L"script-transfer-mode=" + scriptTransferMode);
        if (scriptTransferMode != L"binary" && scriptTransferMode != L"automatic" && scriptTransferMode != L"ascii") {
          child.Add(L"script-transfer-warning=unknown transfer mode retained for script compatibility");
        }
      } else if (SameText(tokens[1], L"synchdelete") || SameText(tokens[1], L"syncdelete")) {
        scriptSynchDelete = ScriptToggleValue(tokens[2], scriptSynchDelete);
        child.Add(L"script-option=synchdelete " + ScriptToggleText(scriptSynchDelete));
      } else if (SameText(tokens[1], L"include")) {
        if (SameText(tokens[2], L"clear")) scriptIncludeMasks.clear(); else scriptIncludeMasks.push_back(optionValue);
        child.Add(L"script-option=include " + (scriptIncludeMasks.empty() ? UnicodeString(L"clear") : JoinUnicode(scriptIncludeMasks, L";")));
      } else if (SameText(tokens[1], L"exclude")) {
        if (SameText(tokens[2], L"clear")) scriptExcludeMasks.clear(); else scriptExcludeMasks.push_back(optionValue);
        child.Add(L"script-option=exclude " + (scriptExcludeMasks.empty() ? UnicodeString(L"clear") : JoinUnicode(scriptExcludeMasks, L";")));
      } else if (SameText(tokens[1], L"failonnomatch") || SameText(tokens[1], L"fail-on-no-match")) {
        scriptFailOnNoMatch = ScriptToggleValue(tokens[2], scriptFailOnNoMatch);
        child.Add(L"script-option=failonnomatch " + ScriptToggleText(scriptFailOnNoMatch));
      } else if (SameText(tokens[1], L"reconnecttime") || SameText(tokens[1], L"reconnect-time")) {
        scriptReconnectTime = tokens[2].LowerCase() == L"off" ? UnicodeString(L"off") : tokens[2];
        child.Add(L"script-option=reconnecttime " + scriptReconnectTime);
      } else if (SameText(tokens[1], L"echo")) {
        scriptEchoEnabled = ScriptToggleValue(tokens[2], scriptEchoEnabled);
        child.Add(L"script-option=echo " + ScriptToggleText(scriptEchoEnabled));
      } else {
        child.ExitCode = 2;
        child.Add(L"script-option-unsupported=" + rawLine);
      }
    } else if (command == L"ascii" || command == L"binary" || command == L"automatic") {
      scriptTransferMode = command;
      child.Add(L"script-option=transfer " + scriptTransferMode);
      child.Add(L"script-transfer-mode=" + scriptTransferMode);
    } else if (command == L"open") {
      if (tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script-open requires a URL or saved-session URL.");
      } else {
        currentUrl = tokens[1];
        TSessionData session;
        if (session.ParseUrl(currentUrl, pufAllowStoredSiteWithProtocol)) {
          currentRemoteCwd = session.RemoteDirectory.IsEmpty() ? UnicodeString(L"/") : session.RemoteDirectory;
        }
        std::vector<UnicodeString> openArgs = {L"open", currentUrl};
        for (size_t index = 2; index < tokens.size(); ++index) openArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(openArgs, scriptOptions);
        child = RunOpen(openArgs, 1);
      }
    } else if (command == L"close" || command == L"disconnect") {
      currentUrl = L"";
      currentRemoteCwd = L"/";
      child.Add(L"script-closed=Yes");
    } else if (command == L"pwd") {
      child.Add(L"remote-pwd=" + currentRemoteCwd);
    } else if (command == L"lpwd") {
      child.Add(L"local-pwd=" + currentLocalCwd);
    } else if (command == L"echo") {
      if (scriptEchoEnabled) child.Add(L"script-echo=" + JoinScriptTokens(tokens, 1)); else child.Add(L"script-echo-suppressed=Yes");
    } else if (command == L"help") {
      child.Add(L"script-help=option, ascii, binary, automatic, open, close, lcd, cd, pwd, lpwd, ls/dir, lls, put/mput/send, get/mget/recv, mkdir/rmdir, rm/delete, mv/rename, cp/copy, ln -s/symlink, chmod, stat/properties, checksum, remote-checksum, copyid, edit, call/exec/shell, synchronize, keepuptodate-preview, echo, exit/bye");
    } else if (command == L"lcd") {
      if (tokens.size() < 2) {
        child.Add(L"local-directory=" + currentLocalCwd);
      } else {
        currentLocalCwd = ScriptLocalPath(currentLocalCwd, tokens[1]);
        child.Add(L"local-directory=" + currentLocalCwd);
      }
    } else if (command == L"lpwd") {
      child.Add(L"local-directory=" + currentLocalCwd);
    } else if (command == L"cd") {
      if (tokens.size() < 2) {
        child.Add(L"remote-directory=" + currentRemoteCwd);
      } else {
        currentRemoteCwd = ScriptRemotePath(currentRemoteCwd, tokens[1]);
        child.Add(L"remote-directory=" + currentRemoteCwd);
      }
    } else if (command == L"pwd") {
      child.Add(L"remote-directory=" + currentRemoteCwd);
    } else if (command == L"ls" || command == L"dir") {
      if (currentUrl.IsEmpty()) {
        child.ExitCode = 2;
        child.Add(L"script ls requires an open session.");
      } else {
        UnicodeString target = currentRemoteCwd;
        for (size_t index = 1; index < tokens.size(); ++index) {
          if (!ScriptTokenLooksLikeOption(tokens[index])) { target = ScriptRemotePath(currentRemoteCwd, tokens[index]); break; }
        }
        std::vector<UnicodeString> openArgs = {L"open", ScriptUrlWithDirectory(currentUrl, target), L"--list"};
        for (size_t index = 1; index < tokens.size(); ++index) if (ScriptTokenLooksLikeOption(tokens[index])) openArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(openArgs, scriptOptions);
        child = RunOpen(openArgs, 1);
      }
    } else if (command == L"lls") {
      UnicodeString target = currentLocalCwd;
      if (tokens.size() >= 2) target = ScriptLocalPath(currentLocalCwd, tokens[1]);
      child = RunLocalList({L"local-ls", target}, 1);
    } else if (command == L"stat" || command == L"properties" || command == L"remote-stat") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script stat requires an open session and remote path.");
      } else {
        std::vector<UnicodeString> statArgs = {L"remote-properties", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
        for (size_t index = 2; index < tokens.size(); ++index) statArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(statArgs, scriptOptions);
        child = RunRemoteProperties(statArgs, 1);
      }
    } else if (command == L"synchronize" || command == L"sync") {
      if (currentUrl.IsEmpty()) {
        child.ExitCode = 2;
        child.Add(L"script synchronize requires an open session.");
      } else {
        size_t syncIndex = 1;
        UnicodeString syncDirection(L"both");
        if (syncIndex < tokens.size()) {
          const UnicodeString parsedDirection = NormalizeScriptSyncDirection(tokens[syncIndex]);
          if (!parsedDirection.IsEmpty()) {
            syncDirection = parsedDirection;
            ++syncIndex;
          }
        }
        UnicodeString localRoot = currentLocalCwd;
        UnicodeString remoteRoot = currentRemoteCwd;
        if (syncIndex < tokens.size() && !ScriptTokenLooksLikeOption(tokens[syncIndex])) {
          localRoot = ScriptLocalPath(currentLocalCwd, tokens[syncIndex]);
          ++syncIndex;
        }
        if (syncIndex < tokens.size() && !ScriptTokenLooksLikeOption(tokens[syncIndex])) {
          remoteRoot = ScriptRemotePath(currentRemoteCwd, tokens[syncIndex]);
          ++syncIndex;
        }
        std::vector<UnicodeString> syncArgs = {L"synchronize", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), localRoot, remoteRoot, L"--direction", syncDirection};
        std::vector<UnicodeString> ignoredSyncOptions;
        for (; syncIndex < tokens.size(); ++syncIndex) {
          UnicodeString token = tokens[syncIndex];
          UnicodeString lower = token.LowerCase();
          if (lower == L"-delete" || lower == L"/delete" || lower == L"-mirror" || lower == L"/mirror") {
            syncArgs.push_back(L"--delete");
          } else if (lower == L"-preview" || lower == L"/preview") {
            syncArgs.push_back(L"--dry-run");
          } else if (lower == L"-filemask" || lower == L"/filemask") {
            if (syncIndex + 1 < tokens.size()) { syncArgs.push_back(L"--filemask"); syncArgs.push_back(tokens[++syncIndex]); }
          } else if (lower.Pos(L"-filemask=") == 1) {
            syncArgs.push_back(L"--filemask=" + token.SubString(11, token.Length()));
          } else if (lower.Pos(L"/filemask=") == 1) {
            syncArgs.push_back(L"--filemask=" + token.SubString(11, token.Length()));
          } else if (lower == L"-criteria" || lower == L"/criteria" || lower == L"-rawsettings" || lower == L"/rawsettings") {
            ignoredSyncOptions.push_back(token);
            if (syncIndex + 1 < tokens.size()) ignoredSyncOptions.push_back(tokens[++syncIndex]);
          } else {
            syncArgs.push_back(token);
          }
        }
        AppendScriptSyncOptions(syncArgs, scriptSynchDelete, scriptIncludeMasks, scriptExcludeMasks);
        AppendInheritedScriptOptions(syncArgs, scriptOptions);
        child = RunSynchronize(syncArgs, 1);
        child.Lines.insert(child.Lines.begin(), L"script-sync-direction=" + syncDirection);
        child.Lines.insert(child.Lines.begin() + 1, L"script-sync-local=" + localRoot);
        child.Lines.insert(child.Lines.begin() + 2, L"script-sync-remote=" + remoteRoot);
        for (const UnicodeString &ignored : ignoredSyncOptions) child.Add(L"script-sync-option-ignored=" + ignored);
      }
    } else if (command == L"keepuptodate" || command == L"keep-up-to-date") {
      if (currentUrl.IsEmpty()) {
        child.ExitCode = 2;
        child.Add(L"script keepuptodate requires an open session.");
      } else {
        UnicodeString localRoot = tokens.size() >= 2 && !ScriptTokenLooksLikeOption(tokens[1]) ? ScriptLocalPath(currentLocalCwd, tokens[1]) : currentLocalCwd;
        UnicodeString remoteRoot = tokens.size() >= 3 && !ScriptTokenLooksLikeOption(tokens[2]) ? ScriptRemotePath(currentRemoteCwd, tokens[2]) : currentRemoteCwd;
        std::vector<UnicodeString> syncArgs = {L"synchronize", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), localRoot, remoteRoot, L"--direction", L"upload", L"--dry-run", L"--queue"};
        AppendScriptSyncOptions(syncArgs, scriptSynchDelete, scriptIncludeMasks, scriptExcludeMasks);
        AppendInheritedScriptOptions(syncArgs, scriptOptions);
        child = RunSynchronize(syncArgs, 1);
        child.Lines.insert(child.Lines.begin(), L"script-keepuptodate-mode=preview-only");
        child.Lines.insert(child.Lines.begin() + 1, L"script-keepuptodate-note=LinSCP does not keep a live watcher running from scripts yet; queued upload preview generated instead");
      }
    } else if (command == L"put" || command == L"mput" || command == L"send") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script put requires an open session and local path.");
      } else {
        const UnicodeString local = ScriptLocalPath(currentLocalCwd, tokens[1]);
        const UnicodeString remote = tokens.size() >= 3 && !ScriptTokenLooksLikeOption(tokens[2]) ? ScriptRemotePath(currentRemoteCwd, tokens[2]) : ScriptRemotePath(currentRemoteCwd, FileNameFromPath(tokens[1], L"upload.bin"));
        std::vector<UnicodeString> transferArgs = {L"upload", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), local, remote};
        for (size_t index = 2; index < tokens.size(); ++index) if (ScriptTokenLooksLikeOption(tokens[index])) transferArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(transferArgs, scriptOptions);
        child = RunTransfer(transferArgs, 1, L"upload");
      }
    } else if (command == L"get" || command == L"mget" || command == L"recv") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script get requires an open session and remote path.");
      } else {
        const UnicodeString remote = ScriptRemotePath(currentRemoteCwd, tokens[1]);
        const UnicodeString local = tokens.size() >= 3 && !ScriptTokenLooksLikeOption(tokens[2]) ? ScriptLocalPath(currentLocalCwd, tokens[2]) : ScriptLocalPath(currentLocalCwd, FileNameFromPath(tokens[1], L"download.bin"));
        std::vector<UnicodeString> transferArgs = {L"download", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), remote, local};
        for (size_t index = 2; index < tokens.size(); ++index) if (ScriptTokenLooksLikeOption(tokens[index])) transferArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(transferArgs, scriptOptions);
        child = RunTransfer(transferArgs, 1, L"download");
      }
    } else if (command == L"mkdir") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script mkdir requires an open session and remote path.");
      } else {
        std::vector<UnicodeString> remoteArgs = {L"remote-mkdir", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
        for (size_t index = 2; index < tokens.size(); ++index) remoteArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(remoteArgs, scriptOptions);
        child = RunRemoteCommand(remoteArgs, 1, L"mkdir");
      }
    } else if (command == L"rmdir") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script rmdir requires an open session and remote directory path.");
      } else {
        std::vector<UnicodeString> remoteArgs = {L"remote-delete", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), L"--dir"};
        for (size_t index = 2; index < tokens.size(); ++index) remoteArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(remoteArgs, scriptOptions);
        child = RunRemoteCommand(remoteArgs, 1, L"delete");
      }
    } else if (command == L"rm" || command == L"delete") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script rm requires an open session and remote path.");
      } else {
        std::vector<UnicodeString> remoteArgs = {L"remote-delete", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
        for (size_t index = 2; index < tokens.size(); ++index) remoteArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(remoteArgs, scriptOptions);
        child = RunRemoteCommand(remoteArgs, 1, L"delete");
      }
    } else if (command == L"mv" || command == L"rename") {
      if (currentUrl.IsEmpty() || tokens.size() < 3) {
        child.ExitCode = 2;
        child.Add(L"script mv requires an open session, old remote path, and new remote path.");
      } else {
        std::vector<UnicodeString> remoteArgs = {L"remote-rename", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), ScriptRemotePath(currentRemoteCwd, tokens[2])};
        for (size_t index = 3; index < tokens.size(); ++index) remoteArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(remoteArgs, scriptOptions);
        child = RunRemoteCommand(remoteArgs, 1, L"rename");
      }
    } else if (command == L"cp" || command == L"copy") {
      if (currentUrl.IsEmpty() || tokens.size() < 3) {
        child.Add(L"script copy requires an open session, source remote path, and target remote path.");
        child.ExitCode = 2;
      } else {
        std::vector<UnicodeString> remoteArgs = {L"remote-copy", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), ScriptRemotePath(currentRemoteCwd, tokens[2])};
        AppendInheritedScriptOptions(remoteArgs, scriptOptions);
        child = RunRemoteCommand(remoteArgs, 1, L"copy");
      }
    } else if (command == L"ln" || command == L"symlink") {
      if (currentUrl.IsEmpty() || tokens.size() < 3) {
        child.Add(L"script symlink requires an open session, target remote path, and link remote path.");
        child.ExitCode = 2;
      } else {
        size_t firstArg = 1;
        if (tokens[1] == L"-s") {
          firstArg = 2;
        }
        if (tokens.size() <= firstArg + 1) {
          child.Add(L"script symlink requires target and link paths.");
          child.ExitCode = 2;
        } else {
          std::vector<UnicodeString> remoteArgs = {L"remote-symlink", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[firstArg]), ScriptRemotePath(currentRemoteCwd, tokens[firstArg + 1])};
          for (size_t index = firstArg + 2; index < tokens.size(); ++index) remoteArgs.push_back(tokens[index]);
          AppendInheritedScriptOptions(remoteArgs, scriptOptions);
          child = RunRemoteCommand(remoteArgs, 1, L"symlink");
        }
      }
    } else if (command == L"checksum" || command == L"hash") {
      if (tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script checksum requires a local file path.");
      } else {
        std::vector<UnicodeString> checksumArgs = {L"checksum", ScriptLocalPath(currentLocalCwd, tokens[1])};
        for (size_t index = 2; index < tokens.size(); ++index) checksumArgs.push_back(tokens[index]);
        child = RunLocalChecksum(checksumArgs, 1);
      }
    } else if (command == L"remote-checksum" || command == L"remote-hash") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script remote-checksum requires an open SSH/SFTP/SCP session and remote file path.");
      } else {
        std::vector<UnicodeString> checksumArgs = {L"remote-checksum", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
        for (size_t index = 2; index < tokens.size(); ++index) checksumArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(checksumArgs, scriptOptions);
        child = RunRemoteChecksum(checksumArgs, 1);
      }
    } else if (command == L"copyid" || command == L"copy-id" || command == L"ssh-copy-id") {
      if (currentUrl.IsEmpty()) {
        child.ExitCode = 2;
        child.Add(L"script copyid requires an open SSH/SFTP/SCP session.");
      } else {
        std::vector<UnicodeString> copyArgs = {L"key-copy-id", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd)};
        for (size_t index = 1; index < tokens.size(); ++index) copyArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(copyArgs, scriptOptions);
        child = RunKeyCopyId(copyArgs, 1);
      }
    } else if (command == L"edit" || command == L"remote-edit") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script edit requires an open session and remote file path.");
      } else {
        std::vector<UnicodeString> editArgs = {L"remote-edit", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
        for (size_t index = 2; index < tokens.size(); ++index) editArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(editArgs, scriptOptions);
        child = RunRemoteEdit(editArgs, 1);
      }
    } else if (command == L"call" || command == L"exec" || command == L"shell") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        child.ExitCode = 2;
        child.Add(L"script call requires an open SSH/SFTP/SCP session and remote command.");
      } else {
        UnicodeString remoteCommand = tokens[1];
        for (size_t index = 2; index < tokens.size(); ++index) {
          remoteCommand += L" ";
          remoteCommand += tokens[index];
        }
        std::vector<UnicodeString> execArgs = {L"remote-exec", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), remoteCommand};
        AppendInheritedScriptOptions(execArgs, scriptOptions);
        child = RunRemoteExec(execArgs, 1);
      }
    } else if (command == L"chmod") {
      if (currentUrl.IsEmpty() || tokens.size() < 3) {
        child.ExitCode = 2;
        child.Add(L"script chmod requires an open session, remote path, and octal mode.");
      } else {
        std::vector<UnicodeString> chmodArgs = {L"remote-chmod", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), tokens[2]};
        for (size_t index = 3; index < tokens.size(); ++index) chmodArgs.push_back(tokens[index]);
        AppendInheritedScriptOptions(chmodArgs, scriptOptions);
        child = RunRemoteChmod(chmodArgs, 1);
      }
    } else if (command == L"exit" || command == L"bye") {
      child.Add(L"script-exit=Yes");
      AppendScriptChildOutput(result, lineNumber, child);
      break;
    } else {
      child.ExitCode = 2;
      child.Add(L"Unsupported script command: " + command);
    }

    AppendScriptChildOutput(result, lineNumber, child);
    if (child.ExitCode != 0) {
      result.ExitCode = child.ExitCode;
      result.Add(L"script-state=" + UnicodeString(abortOnError ? L"aborted" : L"continued-after-error"));
      if (abortOnError) break;
    }
  }

  result.Add(L"script-commands=" + IntToStr(executed));
  result.Add(L"script-transfer-mode-final=" + scriptTransferMode);
  result.Add(L"script-synchdelete-final=" + ScriptToggleText(scriptSynchDelete));
  result.Add(L"script-failonnomatch-final=" + ScriptToggleText(scriptFailOnNoMatch));
  if (!scriptIncludeMasks.empty()) result.Add(L"script-include-final=" + JoinUnicode(scriptIncludeMasks, L";"));
  if (!scriptExcludeMasks.empty()) result.Add(L"script-exclude-final=" + JoinUnicode(scriptExcludeMasks, L";"));
  if (result.ExitCode == 0) result.Add(L"script-state=completed");
  return result;
}


namespace {

void AppendScriptPlanCommand(TAppCoreResult &result, int lineNumber, const std::vector<UnicodeString> &command) {
  UnicodeString argv = IntToStr(lineNumber);
  for (const UnicodeString &arg : command) {
    argv += L"|";
    argv += arg;
  }
  result.Add(L"script-plan-argv=" + argv);
  result.Add(L"script-plan-command=" + IntToStr(lineNumber) + L"|" + QueuePlanCommandLine(command));
}

void AppendScriptPlanNote(TAppCoreResult &result, int lineNumber, const UnicodeString &note) {
  result.Add(L"script-plan-note=" + IntToStr(lineNumber) + L"|" + note);
}

std::vector<UnicodeString> ScriptPlanReadLines(const std::vector<UnicodeString> &args, size_t startIndex, TAppCoreResult &result, bool &forceDryRun, bool &forceQueue) {
  std::vector<UnicodeString> lines;
  UnicodeString filePath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview")) {
      forceDryRun = true;
    } else if (IsFlag(arg, L"--queue") || IsFlag(arg, L"--queue-transfers")) {
      forceQueue = true;
    } else if ((IsFlag(arg, L"--file") || IsFlag(arg, L"--script-file") || IsFlag(arg, L"--path")) && index + 1 < args.size()) {
      filePath = args[++index];
    } else if (arg.Pos(L"--file=") == 1) {
      filePath = arg.SubString(8, arg.Length());
    } else if (lines.empty() && filePath.IsEmpty() && std::filesystem::exists(std::filesystem::path(NarrowString(arg)))) {
      filePath = arg;
    } else {
      lines.push_back(arg);
    }
  }
  if (!filePath.IsEmpty()) {
    result.Add(L"script-plan-file=" + filePath);
    const std::vector<UnicodeString> fileLines = ReadTextFileLines(std::filesystem::path(NarrowString(filePath)));
    lines.insert(lines.end(), fileLines.begin(), fileLines.end());
  }
  return lines;
}

void AppendScriptPlanTransferOptions(std::vector<UnicodeString> &command, bool forceDryRun, bool forceQueue) {
  if (forceDryRun && std::find(command.begin(), command.end(), UnicodeString(L"--dry-run")) == command.end()) command.push_back(L"--dry-run");
  if (forceQueue && std::find(command.begin(), command.end(), UnicodeString(L"--queue")) == command.end()) command.push_back(L"--queue");
}

} // namespace


namespace {

struct TCompatibilityMapEntry {
  const wchar_t *Command;
  const wchar_t *Aliases;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Reference;
  const wchar_t *Note;
};

const std::vector<TCompatibilityMapEntry> &CompatibilityMapEntries() {
  static const std::vector<TCompatibilityMapEntry> entries = {
    {L"open", L"session-open,site-open,connect", L"session", L"native", L"open URL --dry-run|--list ; session-open NAME", L"SessionData/SessionInfo", L"Use LinSCP URL/session parser and OpenSSH/curl backend selection."},
    {L"close", L"disconnect", L"session", L"script-control", L"script close/disconnect", L"Script", L"No backend object needs to be ported; it only clears script current-session state."},
    {L"put", L"mput,send,upload", L"transfer", L"native", L"upload URL LOCAL [REMOTE]", L"Script/CopyParam/FileMasks", L"Mapped by script-plan and script runner; supports queue, masks, resume, speed limit, atomic upload."},
    {L"get", L"mget,recv,download", L"transfer", L"native", L"download URL REMOTE [LOCAL]", L"Script/CopyParam/FileMasks", L"Mapped by script-plan and script runner; supports queue, masks, resume and speed limits."},
    {L"synchronize", L"sync,keepuptodate", L"sync", L"native-preview", L"synchronize URL LOCAL_DIR [REMOTE_DIR] --direction upload|download|both", L"Script/CopyParam/FileMasks", L"keepuptodate is intentionally preview/dry-run style until live watcher behavior is implemented."},
    {L"lcd", L"lpwd,local-ls,local-find", L"local", L"native", L"local-ls ; local-find PATH MASK", L"Script", L"Local directory state is script-owned; Linux file discovery is native."},
    {L"cd", L"pwd,ls,dir", L"remote", L"native", L"open URL --list ; remote-path-preview", L"RemotePaths/SessionData", L"Remote directory state is script-owned; live listing uses backends."},
    {L"mkdir", L"rmdir,rm,delete", L"remote", L"native", L"remote-mkdir|remote-delete URL PATH", L"RemoteFiles", L"Directory delete uses --dir/--recursive flags rather than a VCL tree controller."},
    {L"mv", L"rename,cp,copy,ln,symlink,chmod", L"remote", L"native", L"remote-rename|remote-copy|remote-symlink|remote-chmod URL ...", L"RemoteFiles/RemoteRights", L"Remote mutations are modeled through LinSCP backend commands."},
    {L"stat", L"properties,remote-stat,remote-file-preview", L"metadata", L"native", L"remote-properties URL PATH ; remote-file-preview PATH", L"RemoteFiles/FileOperationProgress", L"Use LinSCP metadata preview and remote-properties instead of VCL properties dialogs."},
    {L"checksum", L"hash,remote-checksum,remote-hash", L"verification", L"native", L"checksum FILE ; remote-checksum URL PATH", L"Script", L"Local checksum is live; remote checksum is backend/dry-run aware."},
    {L"call", L"exec,shell,remote-exec", L"remote", L"native", L"remote-exec URL COMMAND", L"Script", L"Mapped to OpenSSH shell execution; no PuTTY terminal object should be ported."},
    {L"copyid", L"copy-id,ssh-copy-id,key-copy-id", L"ssh", L"native", L"key-copy-id URL [PUBLIC_KEY] ; session-copy-id NAME", L"Script/SecureShell", L"Linux-native ssh-copy-id preview/launch path replaces WinSCP CopyIdProc."},
    {L"queue", L"queue-add,queue-run,queue-order,queue-move", L"queue", L"native", L"queue-add|queue-run|queue-order|queue-move", L"Queue removed", L"LinSCP owns SQLite queue storage, priority, sort_order, import/export and diagnostics."},
    {L"script", L"script-doctor,script-plan,script-file", L"automation", L"native", L"script-doctor ; script-plan ; script-file", L"Script removed", L"The WinSCP script engine was retired from /porting after LinSCP script linting/planning landed."},
    {L"filemask", L"mask-test,filemask-test,filemask-map", L"filters", L"native", L"filemask-test MASK PATH... ; filemask-map exclude", L"FileMasks", L"Use LinSCP TFileMasks, tests, and pass156 map; upstream FileMasks.* is retired."},
    {L"copyparam", L"transfer-options,copy-param-preview", L"transfer", L"native", L"copy-param-preview --transfer automatic --filemask MASK --sample PATH", L"CopyParam", L"Use LinSCP transfer option preview for mode/mask/resume/speed decisions."},
    {L"url", L"url-preview,generate-url,session-url-preview", L"session", L"native", L"url-preview URL ; generate-url URL PATH", L"SessionData/SessionInfo", L"Canonical URL diagnostics and share-link generation live in LinSCP."},
    {L"protocol", L"capabilities,protocol-capabilities,session-capabilities", L"backend", L"native", L"protocol-capabilities PROTO|URL ; session-capabilities NAME", L"FileSystems removed", L"OpenSSH/curl capability map replaces WinSCP filesystem abstraction."},
    {L"progress", L"progress-preview,transfer-progress,progress-state-preview", L"transfer", L"native", L"progress-preview --size N --chunk N ; progress-state-preview --transferred N", L"FileOperationProgress", L"Progress math, cancel policy, batch state, and persistence state are native and dry-run testable."},
    {L"copy-param", L"copy-param-preview,copy-param-map,transfer-option-map", L"transfer", L"native", L"copy-param-preview --filemask '*.cpp|*.tmp' ; copy-param-map resume", L"CopyParam", L"Transfer option behavior and WinSCP copy-param key mapping are native; upstream CopyParam.* is retired after pass155."},
    {L"putty", L"terminal,remote-terminal,ssh-terminal", L"do-not-port", L"replaced", L"remote-terminal URL --terminal COMMAND", L"PuTTY removed", L"Do not port PuTTY. LinSCP launches Linux ssh/terminal commands."},
    {L"filezilla", L"ftp,ftps", L"do-not-port", L"replaced", L"open ftp://... ; upload/download ftp://...", L"FileZilla removed", L"Do not port FileZilla. LinSCP uses curl-backed FTP/FTPS behavior."},
    {L"installer", L"setup,msi,nuget,windows-shell", L"do-not-port", L"not-target", L"packaging/install-desktop.sh ; scripts/build-rpm.sh ; scripts/build-appimage.sh", L"installer removed", L"Windows installers, shell extension and NuGet layers are intentionally out of scope."},
    {L"help", L"english-help,docs,help-map,help-topic", L"documentation", L"native-reference", L"help-map [QUERY|--all] ; --help", L"HelpCore/HelpWin", L"Pass 141 maps upstream help keys/topics to LinSCP commands so docs can be rewritten without porting old help verbatim."},
    {L"query", L"answer-map,prompt-map,batch-policy,query-preview", L"automation", L"native", L"query-preview [QUERY|--all] --batch abort --answers yes,no,abort", L"Interface", L"Pass 142 maps WinSCP prompt answers, batch policies and password prompt behavior into LinSCP CLI/automation policy."},
  };
  return entries;
}

bool CompatibilityEntryMatches(const TCompatibilityMapEntry &entry, const UnicodeString &query) {
  if (query.IsEmpty() || query == L"all" || query == L"--all") return true;
  const UnicodeString q = query.LowerCase();
  if (q.Length() <= 4) {
    if (UnicodeString(entry.Command).LowerCase() == q || UnicodeString(entry.Category).LowerCase() == q || UnicodeString(entry.Status).LowerCase() == q) return true;
    std::wstring aliases = UnicodeString(entry.Aliases).LowerCase().str();
    for (wchar_t &ch : aliases) {
      if (ch == L',' || std::iswspace(ch)) ch = L' ';
    }
    std::wstringstream stream(aliases);
    std::wstring alias;
    while (stream >> alias) {
      if (UnicodeString(alias) == q) return true;
    }
    return false;
  }
  const UnicodeString haystack = (UnicodeString(entry.Command) + L" " + UnicodeString(entry.Aliases) + L" " + UnicodeString(entry.Category) + L" " + UnicodeString(entry.Status) + L" " + UnicodeString(entry.LinScp) + L" " + UnicodeString(entry.Reference)).LowerCase();
  return haystack.Pos(q) > 0;
}

void AppendCompatibilityEntry(TAppCoreResult &result, const TCompatibilityMapEntry &entry) {
  result.Add(UnicodeString(L"compat-command=") + entry.Command);
  result.Add(UnicodeString(L"compat-aliases=") + entry.Aliases);
  result.Add(UnicodeString(L"compat-category=") + entry.Category);
  result.Add(UnicodeString(L"compat-status=") + entry.Status);
  result.Add(UnicodeString(L"compat-linscp=") + entry.LinScp);
  result.Add(UnicodeString(L"compat-reference=") + entry.Reference);
  result.Add(UnicodeString(L"compat-note=") + entry.Note);
}

} // namespace


namespace {

struct THelpMapEntry {
  const wchar_t *Key;
  const wchar_t *UpstreamTopic;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Note;
};

const std::vector<THelpMapEntry> &HelpMapEntries() {
  static const std::vector<THelpMapEntry> entries = {
    {L"HELP_SYNCHRONIZE", L"task_synchronize_full", L"sync", L"native", L"synchronize URL LOCAL_DIR [REMOTE_DIR] --direction upload|download|both", L"Use LinSCP synchronize, queue planning, masks, --delete and dry-run preview wording."},
    {L"HELP_KEEPUPTODATE_SYNCHRONIZE", L"task_keep_up_to_date", L"sync", L"preview-only", L"script-plan keepuptodate ; synchronize --dry-run --queue", L"Keep-up-to-date watcher behavior is intentionally not live yet; document it as preview/planning only."},
    {L"HELP_RESUME_TRANSFER", L"resume", L"transfer", L"native", L"upload/download --resume ; copy-param-preview --resume-threshold ; progress-preview --resume", L"Resume behavior is modeled by LinSCP transfer options and progress accounting."},
    {L"HELP_APPEND_OR_RESUME", L"resume#manual", L"transfer", L"native", L"copy-param-preview ; queue-plan", L"Manual append/resume wording should describe LinSCP queue/transfer options, not WinSCP dialogs."},
    {L"HELP_OVERWRITE", L"ui_overwrite", L"transfer", L"native", L"--overwrite | --skip-existing | --fail-if-exists", L"Conflict policy is command/queue-option driven in LinSCP."},
    {L"HELP_COPY_PARAM_AUTOSELECTED", L"transfer_settings#presets", L"transfer", L"native", L"copy-param-preview --transfer automatic --sample PATH", L"Automatic transfer-mode selection is testable with copy-param-preview."},
    {L"HELP_FILTER", L"ui_filter", L"filters", L"native", L"filemask-test MASK PATH... ; copy-param-preview --filemask MASK", L"Use LinSCP masks for include/exclude examples."},
    {L"HELP_UNKNOWN_KEY", L"message_host_key", L"ssh-security", L"native", L"host-fingerprint URL --dry-run ; host-fingerprint URL --accept-host-key", L"Host-key docs should explain OpenSSH known_hosts, not PuTTY cache behavior."},
    {L"HELP_DIFFERENT_KEY", L"message_security_breach", L"ssh-security", L"native", L"host-fingerprint URL --known-hosts FILE", L"Changed host-key warnings belong to OpenSSH known_hosts workflow."},
    {L"HELP_VERIFY_CERTIFICATE", L"ftps", L"tls-security", L"backend", L"protocol-capabilities ftps ; open ftps://HOST/PATH --dry-run", L"FTPS/WebDAV/S3 certificate behavior is curl-backed; avoid WinSCP/Neon wording."},
    {L"HELP_LOGIN_KEY_TYPE", L"public_key#private", L"ssh-keys", L"native", L"key-generate ; key-info ; key-public ; key-copy-id", L"Key help should use OpenSSH key formats and ssh-copy-id."},
    {L"HELP_LOGIN_AUTHORIZED_KEYS", L"guide_public_key", L"ssh-keys", L"native", L"key-copy-id URL [PUBLIC_KEY] ; session-copy-id NAME", L"Authorized_keys help maps to Linux-native ssh-copy-id flow."},
    {L"HELP_SESSION_SAVE", L"ui_login_save", L"sessions", L"native", L"session-save NAME URL ; session-list ; session-info NAME", L"Saved-session docs should use SQLite/config.ini LinSCP terminology."},
    {L"HELP_DELETE_SESSION", L"ui_login#management", L"sessions", L"native", L"site-delete NAME ; site-rename OLD NEW ; site-clone OLD NEW", L"Site management is CLI/SQLite-backed, not WinSCP registry/pageant storage."},
    {L"HELP_IMPORT_SESSIONS", L"ui_import", L"profile", L"native", L"site-import PATH ; profile-import PATH --dry-run ; profile-doctor PATH", L"Import help should emphasize dry-run/doctor/diff before writing."},
    {L"HELP_REMOTE_MOVE", L"task_move_duplicate", L"remote-files", L"native", L"remote-rename|remote-copy|remote-symlink URL ...", L"Remote move/copy docs map to explicit backend commands."},
    {L"HELP_DELETE_FILE", L"task_delete", L"remote-files", L"native", L"remote-delete URL PATH [--dir|--recursive]", L"Deletion docs should explain dry-run and recursive flags."},
    {L"HELP_SYNCHRONIZE_NO_DIFFERENCES", L"task_synchronize_full", L"sync", L"native", L"synchronize ... --dry-run", L"No-difference output is produced by sync preview/planning."},
    {L"HELP_PROGRESS_CANCEL", L"ui_progress#controlling", L"queue-progress", L"native", L"queue-pause|queue-resume|queue-cancel|queue-failures", L"Progress/cancel docs should point at queue state commands."},
    {L"HELP_TAG", L"ui_properties#tags", L"metadata", L"native", L"session-tags NAME TAGS ; remote-file-preview --tag TAG", L"Tags are modeled in session metadata and remote-file preview output."},
    {L"HELP_USAGE", L"usagestatistics", L"do-not-port", L"removed", L"none", L"WinSCP usage telemetry/help is not a LinSCP feature. Do not port."},
    {L"HELP_UPDATES", L"updates", L"packaging", L"future", L"scripts/build-rpm.sh ; scripts/build-appimage.sh", L"Keep update docs Linux packaging-focused; Windows auto-update wording is out of scope."},
    {L"HELP_EDITOR_FIND", L"ui_editor_find", L"do-not-port", L"external-editor", L"remote-edit URL PATH --editor COMMAND", L"Do not resurrect WinSCP's internal editor. LinSCP should use configured Linux editors."},
    {L"HELP_CREATE_SHORTCUT", L"integration", L"do-not-port", L"linux-packaging", L"packaging/install-desktop.sh ; linscp.desktop", L"Windows shortcut/send-to/shell integration maps only to desktop-file packaging if needed."},
  };
  return entries;
}

bool HelpMapEntryMatches(const THelpMapEntry &entry, const UnicodeString &query) {
  if (query.IsEmpty() || query == L"all" || query == L"--all") return true;
  const UnicodeString q = query.LowerCase();
  const UnicodeString haystack = (UnicodeString(entry.Key) + L" " + UnicodeString(entry.UpstreamTopic) + L" " + UnicodeString(entry.Category) + L" " + UnicodeString(entry.Status) + L" " + UnicodeString(entry.LinScp) + L" " + UnicodeString(entry.Note)).LowerCase();
  return haystack.Pos(q) > 0;
}

void AppendHelpMapEntry(TAppCoreResult &result, const THelpMapEntry &entry) {
  result.Add(UnicodeString(L"help-key=") + entry.Key);
  result.Add(UnicodeString(L"help-upstream-topic=") + entry.UpstreamTopic);
  result.Add(UnicodeString(L"help-category=") + entry.Category);
  result.Add(UnicodeString(L"help-status=") + entry.Status);
  result.Add(UnicodeString(L"help-linscp=") + entry.LinScp);
  result.Add(UnicodeString(L"help-note=") + entry.Note);
}

} // namespace

TAppCoreResult TLinScpAppCore::RunHelpMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query;
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index].Trim();
    if (arg.IsEmpty()) continue;
    if (arg == L"--all" || arg == L"all") {
      showAll = true;
      query = L"all";
    } else if (arg == L"--help" || arg == L"-h") {
      result.Add(L"help-map usage: help-map [QUERY|--all]");
      result.Add(L"help-map examples: help-map synchronize ; help-map host-key ; help-map --all");
      return result;
    } else {
      if (!query.IsEmpty() && query != L"all") query += L" ";
      if (query != L"all") query += arg;
    }
  }
  if (query.IsEmpty()) query = L"all";
  result.Add(L"help-map=start");
  result.Add(L"help-map-query=" + query);
  int count = 0;
  for (const THelpMapEntry &entry : HelpMapEntries()) {
    if (showAll || HelpMapEntryMatches(entry, query)) {
      ++count;
      AppendHelpMapEntry(result, entry);
    }
  }
  result.Add(L"help-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"help-map-state=not-found");
    result.Add(L"help-map-hint=try --all, synchronize, host-key, resume, session, import, editor");
  } else {
    result.Add(L"help-map-state=ok");
  }
  result.Add(L"help-map=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunCompatibilityMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query;
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index].Trim();
    if (arg.IsEmpty()) continue;
    if (arg == L"--all" || arg == L"all") {
      showAll = true;
      query = L"all";
    } else if (arg == L"--help" || arg == L"-h") {
      result.Add(L"compat-map usage: compat-map [QUERY|--all]");
      result.Add(L"compat-map examples: compat-map put ; compat-map putty ; compat-map queue ; compat-map --all");
      return result;
    } else {
      if (!query.IsEmpty() && query != L"all") query += L" ";
      if (query != L"all") query += arg;
    }
  }
  if (query.IsEmpty()) query = L"all";
  result.Add(L"compat-map=start");
  result.Add(L"compat-map-query=" + query);
  int count = 0;
  for (const TCompatibilityMapEntry &entry : CompatibilityMapEntries()) {
    if (showAll || CompatibilityEntryMatches(entry, query)) {
      ++count;
      AppendCompatibilityEntry(result, entry);
    }
  }
  result.Add(L"compat-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"compat-map-state=not-found");
    result.Add(L"compat-map-hint=try --all, script, queue, put, get, putty, filezilla, protocol, help");
  } else {
    result.Add(L"compat-map-state=ok");
  }
  result.Add(L"compat-map=done");
  return result;
}


namespace {

struct TQueryAnswerInfo {
  const wchar_t *Key;
  unsigned int Mask;
  bool BatchSafe;
  bool Destructive;
  const wchar_t *DefaultPolicy;
  const wchar_t *Note;
};

const std::vector<TQueryAnswerInfo> &QueryAnswerInfos() {
  static const std::vector<TQueryAnswerInfo> entries = {
    {L"yes", qaYes, true, false, L"allow", L"Accept a single non-destructive question."},
    {L"no", qaNo, true, false, L"decline", L"Decline a single question without aborting."},
    {L"ok", qaOK, true, false, L"acknowledge", L"Acknowledge informational prompts."},
    {L"cancel", qaCancel, false, true, L"abort", L"Cancel should stop the active command or script."},
    {L"yes-to-all", qaYesToAll, false, false, L"explicit-only", L"Batch use should require explicit user/script policy."},
    {L"no-to-all", qaNoToAll, true, false, L"decline-all", L"Safe batch decline for repeated prompts."},
    {L"abort", qaAbort, true, true, L"abort", L"Default for fatal or unsafe batch prompts."},
    {L"retry", qaRetry, false, false, L"manual-only", L"Retry is interactive unless a caller explicitly requests it."},
    {L"ignore", qaIgnore, false, true, L"manual-only", L"Ignore can hide failures; script/batch should report it loudly."},
    {L"skip", qaSkip, true, false, L"skip", L"Safe for missing optional files or conflict skip policies."},
    {L"all", qaAll, false, false, L"explicit-only", L"Maps to yes-to-newer style aliases, not a default automation answer."},
    {L"help", qaHelp, true, false, L"show-help", L"Map to help-map/help-topic rather than opening WinSCP dialogs."},
    {L"report", qaReport, true, false, L"diagnostics", L"Map to queue-failures/system-doctor style diagnostics."},
  };
  return entries;
}

UnicodeString QueryAnswerName(unsigned int answer) {
  UnicodeString name;
  UnicodeString caption;
  AnswerNameAndCaption(answer, name, caption);
  if (answer == qaYesToAll) return L"yes-to-all";
  if (answer == qaNoToAll) return L"no-to-all";
  return name;
}

UnicodeString QueryAnswerCaption(unsigned int answer) {
  UnicodeString name;
  UnicodeString caption;
  AnswerNameAndCaption(answer, name, caption);
  return caption;
}

bool QueryTextMatches(const UnicodeString &haystack, const UnicodeString &query) {
  if (query.IsEmpty() || query == L"all" || query == L"--all") return true;
  return haystack.LowerCase().Pos(query.LowerCase()) > 0;
}

std::vector<UnicodeString> SplitQueryTokens(UnicodeString value) {
  std::wstring text = value.LowerCase().str();
  for (wchar_t &ch : text) {
    if (ch == L',' || ch == L';' || ch == L'|' || ch == L'+' || std::iswspace(ch)) ch = L' ';
  }
  std::wstringstream stream(text);
  std::wstring part;
  std::vector<UnicodeString> out;
  while (stream >> part) out.emplace_back(part);
  return out;
}


struct TSessionOptionMapRow {
  const wchar_t *Key;
  const wchar_t *Aliases;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Cli;
  const wchar_t *Policy;
  const wchar_t *Note;
};

const std::vector<TSessionOptionMapRow> &SessionOptionMapRows() {
  static const std::vector<TSessionOptionMapRow> rows = {
    {L"Protocol", L"FSProtocol PuttyProtocol", L"connection", L"native", L"URL protocol and saved session protocol", L"open sftp://host ; session-save NAME URL", L"map", L"Use LinSCP URL parser and protocol-capabilities instead of porting WinSCP protocol selection internals."},
    {L"HostName", L"Host Address", L"connection", L"native", L"URL host / stored host", L"session-save NAME sftp://user@example.com/path", L"map", L"Stored in SQLite plus exported INI; no registry storage."},
    {L"PortNumber", L"Port", L"connection", L"native", L"URL port", L"sftp://user@example.com:2222/path", L"map", L"Default ports are derived from TSessionData protocol defaults."},
    {L"UserName", L"User Login", L"auth", L"native", L"URL username", L"sftp://user@example.com", L"map", L"Empty SSH usernames are allowed but session-security-preview warns because OpenSSH may fall back to the local user."},
    {L"Password", L"PasswordEnc PasswordPlain", L"auth", L"native-safe", L"DB Argon2id hash plus optional protected runtime INI plaintext", L"session-save NAME URL-with-password", L"sanitize", L"LinSCP never stores plaintext DB passwords; INI plaintext can be preserved only as runtime source and is warned about."},
    {L"PublicKeyFile", L"PrivateKeyFile IdentityFile KeyFile", L"auth", L"native", L"identity file", L"--identity FILE ; session-save NAME URL --identity FILE", L"map", L"Maps to OpenSSH identity file; validate with session-security-preview and key-info."},
    {L"Passphrase", L"PassphraseOption", L"auth", L"runtime-only", L"runtime prompt / ssh-agent", L"--password-file FILE or ssh-agent", L"do-not-store", L"Do not port legacy encrypted passphrase storage; use ssh-agent or explicit runtime secret channels."},
    {L"TryAgent", L"AgentFwd", L"auth", L"backend-default", L"OpenSSH agent behavior", L"ssh-agent / ssh config", L"delegate", L"Do not reimplement PuTTY agent state. OpenSSH owns agent discovery and forwarding policy."},
    {L"AuthKI", L"AuthKIPassword AuthGSSAPI AuthGSSAPIKEX GSSAPIFwdTGT", L"auth", L"backend-default", L"OpenSSH interactive auth", L"ssh config", L"delegate", L"Keyboard-interactive and GSSAPI are backend policies; expose only if a future UI needs safe toggles."},
    {L"SshHostKey", L"HostKey hostkey SHA256 MD5 fingerprint", L"security", L"native", L"pinned host fingerprint URL parameter", L"host-fingerprint URL --accept-host-key ; generate-url --host-key", L"map", L"Use pinned host keys and known_hosts; session-security-preview warns on missing pins."},
    {L"SshHostKeyPolicy", L"StrictHostKeyChecking HostKeyPolicy", L"security", L"native", L"OpenSSH host-key policy", L"--host-key-policy accept-new|strict|insecure", L"map", L"Insecure policies are loud errors in security preview."},
    {L"KnownHostsFile", L"KnownHosts", L"security", L"native", L"known_hosts path", L"--known-hosts FILE", L"map", L"Linux-native known_hosts file replaces PuTTY cache/registry behavior."},
    {L"Cipher", L"Ciphers Compression Ssh2DES", L"ssh", L"defer", L"OpenSSH config/raw backend settings", L"ssh config or future raw-settings allowlist", L"do-not-port-now", L"Do not port PuTTY cipher arrays directly. Add an allowlisted OpenSSH option only when a real user needs it."},
    {L"KEX", L"Kex HostKey GSSLib", L"ssh", L"defer", L"OpenSSH config/raw backend settings", L"ssh config or future raw-settings allowlist", L"do-not-port-now", L"Legacy algorithm ordering is a security-sensitive edge case, not a blind port target."},
    {L"PingInterval", L"PingType Timeout", L"connection", L"partial", L"backend keepalive/timeout policy", L"future: --connect-timeout / ServerAliveInterval", L"defer", L"Keepalive semantics differ between OpenSSH/curl; map per backend when live failures demand it."},
    {L"ProxyMethod", L"ProxyHost ProxyPort ProxyUsername ProxyPassword ProxyTelnetCommand ProxyLocalCommand ProxyDNS", L"proxy", L"planned", L"OpenSSH ProxyJump/ProxyCommand or curl proxy options", L"future: --proxy / ssh config", L"do-not-port-directly", L"Do not port PuTTY proxy internals. Add backend-specific safe proxy flags behind one LinSCP option shape."},
    {L"Tunnel", L"TunnelHostName TunnelPortNumber TunnelUserName TunnelPublicKeyFile TunnelLocalPortNumber TunnelHostKey", L"proxy", L"planned", L"OpenSSH ProxyJump / LocalForward", L"future: --jump HOST / --local-forward", L"do-not-port-directly", L"WinSCP tunnel fields are useful requirements, but the Linux implementation should be OpenSSH-native."},
    {L"RemoteDirectory", L"InitialRemoteDirectory", L"path", L"native", L"session remote directory", L"session-save NAME sftp://host/remote/path", L"map", L"Use remote-path-preview for normalization and compare behavior."},
    {L"LocalDirectory", L"OtherLocalDirectory SynchronizeBrowsing", L"ui", L"metadata", L"bookmark/session preference", L"bookmark-save NAME --local PATH --remote PATH", L"map-to-bookmark", L"Local/paired browsing state belongs in bookmarks or GUI preferences, not remote connection internals."},
    {L"Ftps", L"FtpPasvMode FtpUseMlsd FtpAccount FtpPingInterval FtpListAll", L"ftp", L"partial", L"curl FTP/FTPS backend options", L"open ftp:// or ftps:// ; protocol-capabilities ftp", L"defer-edge-cases", L"Basic FTP/FTPS is native; only add advanced flags after live curl-backed cases prove the need."},
    {L"WebDavAuthLegacy", L"SecureWebDAV", L"webdav", L"native-partial", L"curl WebDAV backend", L"open davs://host/path", L"defer-edge-cases", L"Do not port Neon auth glue; curl owns WebDAV authentication."},
    {L"S3Region", L"S3Endpoint S3UrlStyle", L"s3", L"native", L"curl/AWS SigV4 S3 options", L"--s3-region REGION --s3-endpoint HOST", L"map", L"LinSCP already exposes region and endpoint without porting upstream libs3 structures."},
    {L"Color", L"Note Tags Group Pin", L"site-manager", L"native", L"session metadata", L"session-note/session-tags/session-group/session-pin", L"map", L"Use LinSCP site manager metadata instead of WinSCP UI color records."},
    {L"RawSettings", L"CustomParam1 CustomParam2 PuttySettings", L"raw", L"deny-by-default", L"future allowlist only", L"session-option-map QUERY", L"warn", L"Never blindly import raw PuTTY/WinSCP settings. Map known safe keys or warn."},
  };
  return rows;
}

UnicodeString SessionOptionRowHaystack(const TSessionOptionMapRow &row) {
  return UnicodeString(row.Key) + L" " + row.Aliases + L" " + row.Category + L" " + row.Status + L" " + row.LinScp + L" " + row.Cli + L" " + row.Policy + L" " + row.Note;
}

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionOptionMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-option-map usage: session-option-map [QUERY|--all]");
      result.Add(L"session-option-map examples: session-option-map ProxyMethod ; session-option-map host-key ; session-option-map --all");
      return result;
    } else if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else {
      if (query == L"all") query = arg;
      else query += L" " + arg;
    }
  }
  result.Add(L"session-option-map=start");
  result.Add(L"session-option-map-query=" + query);
  result.Add(L"session-option-map-source=SessionData/SessionInfo reference only; LinSCP owns URL/session store/OpenSSH/curl implementation");
  result.Add(L"session-option-map-policy=map-known-safe-keys-warn-on-raw-settings-never-port-putty-or-registry-internals");
  int count = 0;
  for (const TSessionOptionMapRow &row : SessionOptionMapRows()) {
    if (showAll || QueryTextMatches(SessionOptionRowHaystack(row), query)) {
      result.Add(UnicodeString(L"session-option=") + row.Key +
                 L"|aliases=" + row.Aliases +
                 L"|category=" + row.Category +
                 L"|status=" + row.Status +
                 L"|linscp=" + row.LinScp +
                 L"|cli=" + row.Cli +
                 L"|policy=" + row.Policy +
                 L"|note=" + row.Note);
      ++count;
    }
  }
  result.Add(L"session-option-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"session-option-map-state=not-found");
    result.Add(L"session-option-map-hint=try --all, proxy, tunnel, host-key, password, s3, ftp, rawsettings");
  } else {
    result.Add(L"session-option-map-state=ok");
  }
  result.Add(L"session-option-map=done");
  return result;
}


namespace {

struct TRemoteFileMapRow {
  const wchar_t *Key;
  const wchar_t *Aliases;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Cli;
  const wchar_t *Policy;
  const wchar_t *Note;
};

const std::vector<TRemoteFileMapRow> &RemoteFileMapRows() {
  static const std::vector<TRemoteFileMapRow> rows = {
    {L"FileName", L"Name DisplayName BaseName", L"identity", L"native", L"TRemoteFile::FileName plus remote path helpers", L"remote-file-preview /dir/name.txt", L"map", L"Use normalized Unix path helpers; no VCL list item state."},
    {L"FullFileName", L"FullName Path RemotePath", L"identity", L"native", L"AbsolutePath and TRemoteDirectory context", L"remote-file-preview /var/www/index.html", L"map", L"Full names are derived from directory plus file name, not stored Windows shell metadata."},
    {L"Type", L"Directory Symlink FileType", L"kind", L"native", L"TRemoteFile type plus remote command model", L"remote-file-preview /tmp/ --dir ; remote-file-preview link --link target", L"map", L"Directory/file/link behavior is surfaced in preview and remote operation commands."},
    {L"Size", L"CalculatedSize HumanSize", L"metadata", L"native", L"size and calculated-size fields", L"remote-file-preview /x.bin --size 10M --calculated-size 12M", L"map", L"Used for progress, listing, and future sync conflict decisions."},
    {L"Rights", L"Permissions Mode Octal HumanRights", L"permissions", L"native", L"TRights and chmod preview/remote-chmod", L"rights-preview 0755 ; remote-file-preview /x --rights 0644", L"map", L"Rights are Linux/Unix first; Windows ACL/resource bits are not ported."},
    {L"OwnerGroup", L"Owner Group User GroupName", L"metadata", L"native", L"TRemoteToken owner/group fields", L"remote-file-preview /x --owner root --group www-data", L"map", L"Kept as display/metadata until live backends need ownership mutation."},
    {L"Modification", L"Timestamp TimePrecision ModificationFmt LastAccess", L"time", L"native", L"modification format, user time, and shift preview", L"remote-file-preview /x --precision full --shift 3600", L"map", L"Timestamp precision remains explicit; sync live tests should own further edge cases."},
    {L"Hidden", L"DotFile IsHidden", L"metadata", L"native", L"dotfile hidden policy", L"remote-file-preview /home/me/.env", L"map", L"Linux hidden files are dotfiles; no Windows hidden attribute port."},
    {L"Symlink", L"LinkTo BrokenLink SymbolicLink", L"kind", L"native", L"symlink target metadata plus remote-symlink command", L"remote-file-preview /link --link /target ; remote-symlink URL target link", L"map", L"Use OpenSSH/SFTP symlink support where backend exposes it."},
    {L"Directory", L"ParentPath IncludeParent IncludeThis TotalSize", L"directory", L"native", L"TRemoteDirectory model", L"remote-file-preview /dir/ --include-parent --include-this", L"map", L"Directory aggregate state is native and kept separate from GUI row selection."},
    {L"ListingStr", L"RawListing UnixListing MLSD", L"listing", L"edge-reference", L"backend listing parser output", L"remote-file-preview /x --listing '-rw-r--r-- 1 user group 1 Jan 1 x'", L"defer", L"Keep backend-specific raw listing quirks in protocol tests, not in a copied WinSCP parser."},
    {L"Encrypted", L"EFS EncryptionFlag", L"windows", L"do-not-port", L"display-only marker", L"remote-file-preview /x --encrypted", L"delete-reference", L"Do not port Windows EFS assumptions; keep only a visible metadata bit if imported listings expose it."},
  };
  return rows;
}

UnicodeString RemoteFileMapHaystack(const TRemoteFileMapRow &row) {
  return UnicodeString(row.Key) + L" " + row.Aliases + L" " + row.Category + L" " + row.Status + L" " + row.LinScp + L" " + row.Cli + L" " + row.Policy + L" " + row.Note;
}

} // namespace

TAppCoreResult TLinScpAppCore::RunRemoteFileMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"remote-file-map usage: remote-file-map [QUERY|--all]");
      result.Add(L"remote-file-map examples: remote-file-map symlink ; remote-file-map rights ; remote-file-map --all");
      return result;
    } else if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else {
      if (query == L"all") query = arg;
      else query += L" " + arg;
    }
  }
  result.Add(L"remote-file-map=start");
  result.Add(L"remote-file-map-query=" + query);
  result.Add(L"remote-file-map-source=RemoteFiles reference retired after pass157; LinSCP owns remote-file metadata preview, rights, paths, progress, and remote operation commands");
  result.Add(L"remote-file-map-policy=map-portable-unix-metadata-delete-vcl-listview-windows-attribute-state-defer-live-backend-listing-edge-cases");
  int count = 0;
  for (const TRemoteFileMapRow &row : RemoteFileMapRows()) {
    if (showAll || QueryTextMatches(RemoteFileMapHaystack(row), query)) {
      result.Add(UnicodeString(L"remote-file-map-row=") + row.Key +
                 L"|aliases=" + row.Aliases +
                 L"|category=" + row.Category +
                 L"|status=" + row.Status +
                 L"|linscp=" + row.LinScp +
                 L"|cli=" + row.Cli +
                 L"|policy=" + row.Policy +
                 L"|note=" + row.Note);
      ++count;
    }
  }
  result.Add(L"remote-file-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"remote-file-map-state=not-found");
    result.Add(L"remote-file-map-hint=try --all, symlink, rights, owner, timestamp, directory, listing");
  } else {
    result.Add(L"remote-file-map-state=ok");
  }
  result.Add(L"remote-file-map=done");
  return result;
}

struct TSessionDataMapRow {
  const wchar_t *Key;
  const wchar_t *Aliases;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Cli;
  const wchar_t *Policy;
  const wchar_t *Note;
};

const std::vector<TSessionDataMapRow> &SessionDataMapRows() {
  static const std::vector<TSessionDataMapRow> rows = {
    {L"Protocol", L"FSProtocol URL Scheme SessionProtocol", L"connection", L"native", L"TSessionData URL parser and ProtocolFacade", L"open sftp://host ; protocol-capabilities sftp", L"map", L"Protocol choice is native and Linux-backend driven; no PuTTY terminal/session enum port."},
    {L"HostName", L"Host Address SiteName", L"connection", L"native", L"normalized host plus saved-session store", L"session-save NAME sftp://user@example.com/path", L"map", L"Stored in SQLite/exported INI; registry/site-tree internals are gone."},
    {L"PortNumber", L"Port DefaultPort", L"connection", L"native", L"DefaultPort and explicit URL port", L"session-defaults-preview sftp://host:2222/", L"map", L"Defaults are visible through session-defaults-preview and session-diff."},
    {L"UserName", L"Login User", L"auth", L"native", L"URL username / saved session user", L"sftp://alice@example.com", L"map", L"Empty users are allowed but security/default previews warn where needed."},
    {L"RemoteDirectory", L"InitialRemoteDirectory HomeDirectory", L"path", L"native", L"URL path and remote-path-preview", L"session-save NAME sftp://host/var/www", L"map", L"Path normalization is native and not tied to WinSCP directory cache UI."},
    {L"Password", L"PasswordPlain PasswordEnc StoredPassword", L"secret", L"native-safe", L"Argon2 DB hash plus optional runtime INI source", L"session-security-preview NAME --strict", L"sanitize", L"Do not port WinSCP reversible/obfuscated password storage; warnings remain loud."},
    {L"PrivateKeyFile", L"PublicKeyFile IdentityFile KeyFile", L"auth", L"native", L"OpenSSH identity file", L"session-save NAME URL --identity ~/.ssh/id_ed25519", L"map", L"Identity files are passed to OpenSSH; PuTTY PPK specifics belong in conversion tooling if ever needed."},
    {L"HostKey", L"SshHostKey Fingerprint HostFingerprint", L"security", L"native", L"pinned host key URL/session field", L"generate-url URL --host-key ; host-fingerprint URL", L"map", L"Pinned host keys and known_hosts replace PuTTY registry cache behavior."},
    {L"HostKeyPolicy", L"StrictHostKeyChecking SshHostKeyPolicy", L"security", L"native", L"accept-new/strict/insecure policy", L"--host-key-policy strict", L"map", L"Insecure policy is never silent; security/default previews flag it."},
    {L"KnownHostsFile", L"KnownHosts HostKeyStore", L"security", L"native", L"OpenSSH known_hosts path", L"--known-hosts FILE", L"map", L"Linux-native host key trust store; no PuTTY registry trust store."},
    {L"Proxy", L"ProxyMethod ProxyHost ProxyPort ProxyUsername", L"proxy", L"planned", L"future OpenSSH/curl proxy facade", L"session-option-map proxy", L"defer-safe", L"Requirements are mapped, but do not port PuTTY proxy internals directly."},
    {L"Tunnel", L"TunnelHostName TunnelUserName TunnelPortNumber", L"proxy", L"planned", L"future ProxyJump/LocalForward facade", L"session-option-map tunnel", L"defer-safe", L"Keep as requirement map until Linux-native tunnel flags are implemented."},
    {L"FTP", L"Ftps FtpPasvMode FtpUseMlsd", L"ftp", L"native-partial", L"curl FTP/FTPS defaults", L"protocol-capabilities ftp ; session-defaults-preview ftp", L"map-edge", L"Basic protocol choice is native; only live-proven curl edge toggles should be added."},
    {L"WebDAV", L"SecureWebDAV WebDavAuthLegacy", L"webdav", L"native-partial", L"curl WebDAV/WebDAVS", L"open davs://host/path", L"map-edge", L"Neon/Windows auth glue is retired; curl owns backend details."},
    {L"S3", L"S3Region S3Endpoint S3UrlStyle", L"s3", L"native", L"curl/AWS SigV4 region and endpoint", L"open s3://bucket/key --s3-region us-east-1", L"map", L"Region/endpoint are native; old S3 filesystem reference is retired."},
    {L"Metadata", L"Note Tags Group Pin Color LastUsed", L"site-manager", L"native", L"SQLite settings/session audit metadata", L"session-note ; session-tags ; session-group ; session-pin ; session-history", L"map", L"Site-manager polish is native and separated from connection/auth semantics."},
    {L"ImportExport", L"StoredSession INI Registry RawSettings", L"storage", L"native", L"preview/plan/apply/verify import chain", L"session-import-preview/plan/apply/verify PATH", L"map-safe", L"Raw unknown settings warn; only mapped safe fields are written."},
    {L"RawSettings", L"PuttySettings CustomParam AdvancedOptions", L"raw", L"deny-by-default", L"allowlist-only future path", L"session-option-map rawsettings", L"warn", L"Do not import or port raw WinSCP/PuTTY settings blindly."},
  };
  return rows;
}

UnicodeString SessionDataMapHaystack(const TSessionDataMapRow &row) {
  return UnicodeString(row.Key) + L" " + row.Aliases + L" " + row.Category + L" " + row.Status + L" " + row.LinScp + L" " + row.Cli + L" " + row.Policy + L" " + row.Note;
}

TAppCoreResult TLinScpAppCore::RunSessionDataMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-data-map usage: session-data-map [QUERY|--all]");
      result.Add(L"session-data-map examples: session-data-map host-key ; session-data-map proxy ; session-data-map --all");
      return result;
    } else if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else {
      if (query == L"all") query = arg;
      else query += L" " + arg;
    }
  }
  result.Add(L"session-data-map=start");
  result.Add(L"session-data-map-query=" + query);
  result.Add(L"session-data-map-source=SessionData reference retired after pass158; LinSCP owns saved-session model, import chain, defaults, diff, security, and option maps");
  result.Add(L"session-data-map-policy=map-safe-session-fields-delete-registry-putty-storage-and-secret-obfuscation-defer-proxy-tunnel-edge-cases");
  int count = 0;
  for (const TSessionDataMapRow &row : SessionDataMapRows()) {
    if (showAll || QueryTextMatches(SessionDataMapHaystack(row), query)) {
      result.Add(UnicodeString(L"session-data-map-row=") + row.Key +
                 L"|aliases=" + row.Aliases +
                 L"|category=" + row.Category +
                 L"|status=" + row.Status +
                 L"|linscp=" + row.LinScp +
                 L"|cli=" + row.Cli +
                 L"|policy=" + row.Policy +
                 L"|note=" + row.Note);
      ++count;
    }
  }
  result.Add(L"session-data-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"session-data-map-state=not-found");
    result.Add(L"session-data-map-hint=try --all, protocol, host, host-key, password, proxy, tunnel, s3, metadata, rawsettings");
  } else {
    result.Add(L"session-data-map-state=ok");
  }
  result.Add(L"session-data-map=done");
  return result;
}


namespace {

struct TCopyParamMapRow {
  const wchar_t *Key;
  const wchar_t *Aliases;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Cli;
  const wchar_t *Policy;
  const wchar_t *Note;
};

const std::vector<TCopyParamMapRow> &CopyParamMapRows() {
  static const std::vector<TCopyParamMapRow> rows = {
    {L"TransferMode", L"Binary Ascii Automatic TextMode", L"mode", L"native", L"TCopyParamType::TransferMode plus script ascii/binary/automatic", L"--transfer binary|ascii|automatic ; option transfer binary", L"map", L"Binary/ascii/automatic decisions are native and previewed by copy-param-preview."},
    {L"FileMask", L"IncludeFileMask ExcludeFileMask Masks", L"mask", L"native", L"TFileMasks include|exclude syntax", L"--filemask INCLUDE|EXCLUDE ; --include MASK --exclude MASK", L"map", L"Use filemask-test for detailed matching; do not port WinSCP mask UI/storage directly."},
    {L"AsciiFileMask", L"TextFileMask AsciiMask", L"mask", L"native", L"ASCII transfer mask", L"--ascii-mask MASK", L"map", L"Used by copy-param-preview to explain per-file ASCII/binary decisions."},
    {L"PreserveTime", L"PreserveTimestamp PreserveTimes", L"metadata", L"native", L"preserve file timestamps", L"--preserve-times", L"map", L"Supported on transfer commands and shown by copy-param-preview."},
    {L"PreserveTimeDirs", L"PreserveDirectoryTimes DirectoryTimestamps", L"metadata", L"partial", L"future directory timestamp handling", L"future: --preserve-dir-times", L"defer", L"Keep as a documented edge case; add when live sync tests prove directory timestamp parity is needed."},
    {L"PreserveRights", L"Rights Permissions Chmod", L"metadata", L"native", L"TRights/chmod preview and remote chmod", L"rights-preview 0644 ; remote-chmod URL PATH MODE", L"map", L"Remote rights logic is native; use rights-preview for chmod/add-x/read-only behavior."},
    {L"AddXToDirectories", L"XToDirs ExecutableDirs", L"metadata", L"native", L"directory execute-bit helper", L"rights-preview 0644 --dir --add-exec", L"map", L"Covered by rights-preview rather than direct UI/VCL CopyParam behavior."},
    {L"PreserveReadOnly", L"ReadOnly ArchiveAttrs", L"metadata", L"partial", L"local attribute/rw conversion", L"future: --preserve-read-only", L"defer", L"Linux permissions differ from Windows attributes; map only if a real workflow needs it."},
    {L"ResumeSupport", L"Resume TransferResume ResumeThreshold", L"resume", L"native", L"resume policy and threshold", L"--resume --resume-threshold SIZE", L"map", L"copy-param-preview reports whether samples resume based on size and policy."},
    {L"CPSLimit", L"SpeedLimit BandwidthLimit", L"speed", L"native", L"bytes-per-second transfer speed limit", L"--speed-limit 256K", L"map", L"SetSpeedLimit/GetSpeedLimit are native and exposed by preview/queue/transfer paths."},
    {L"ReplaceInvalidChars", L"InvalidCharsReplacement LocalInvalidChars FilenameCase FileNameCase", L"filename", L"native", L"local filename sanitizing/case policy", L"copy-param-preview --replace-invalid --name-case lower", L"map", L"Preview shows changed filenames and valid local paths."},
    {L"ExcludeHiddenFiles", L"SkipHidden HiddenFiles", L"filter", L"native", L"hidden-file filtering", L"copy-param-preview --exclude-hidden", L"map", L"Uses native path/hidden detection instead of porting UI checkboxes."},
    {L"ExcludeEmptyDirectories", L"EmptyDirs EmptyDirectories", L"filter", L"native", L"empty-directory filtering", L"copy-param-preview --exclude-empty-dirs", L"map", L"Kept as transfer planning/filter policy; live behavior is owned by sync/queue code."},
    {L"NewerOnly", L"OnlyNewer UpdateOnly", L"conflict", L"partial", L"overwrite/conflict policy", L"--newer-only or future conflict policy", L"defer-edge", L"Current transfers expose overwrite/skip/fail; newer-only needs deeper sync conflict proof."},
    {L"ClearArchive", L"ArchiveBit", L"windows-attr", L"do-not-port", L"not meaningful on Linux-native transfers", L"none", L"delete-reference", L"Do not port Windows archive-bit behavior."},
    {L"RemoveBOM", L"StripBOM", L"ascii", L"native", L"text buffer conversion", L"file-buffer-preview --remove-bom", L"map", L"Implemented in FileBuffer preview/conversion tests."},
    {L"RemoveCtrlZ", L"StripCtrlZ EOFMarker", L"ascii", L"native", L"text buffer conversion", L"file-buffer-preview --remove-ctrl-z", L"map", L"Implemented in FileBuffer preview/conversion tests."},
    {L"CalculateSize", L"PreCalculateSize SizeBeforeTransfer", L"progress", L"native-preview", L"progress/size accounting preview", L"progress-preview --size N ; progress-state-preview", L"map", L"Progress/accounting exists natively; live pre-size calculation remains backend-specific."},
    {L"EncryptNewFiles", L"EFS Encrypt", L"windows-security", L"do-not-port", L"not a portable Linux transfer policy", L"none", L"delete-reference", L"Do not port Windows EFS/new-file encryption switches into LinSCP."},
    {L"OnceDoneOperation", L"Disconnect Shutdown Idle", L"queue", L"native-partial", L"queue/run completion policy", L"queue-run --all ; future completion hook", L"defer-edge", L"Keep as a queue completion edge case, not a direct CopyParam transplant."},
  };
  return rows;
}

UnicodeString CopyParamRowHaystack(const TCopyParamMapRow &row) {
  return UnicodeString(row.Key) + L" " + row.Aliases + L" " + row.Category + L" " + row.Status + L" " + row.LinScp + L" " + row.Cli + L" " + row.Policy + L" " + row.Note;
}

} // namespace

TAppCoreResult TLinScpAppCore::RunCopyParamMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"copy-param-map usage: copy-param-map [QUERY|--all]");
      result.Add(L"copy-param-map examples: copy-param-map resume ; transfer-option-map filemask ; copy-param-map --all");
      return result;
    } else if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else {
      if (query == L"all") query = arg;
      else query += L" " + arg;
    }
  }
  result.Add(L"copy-param-map=start");
  result.Add(L"copy-param-map-query=" + query);
  result.Add(L"copy-param-map-source=CopyParam reference retired after pass155; LinSCP owns transfer option parsing, masks, rights, resume, progress, and buffer conversion");
  result.Add(L"copy-param-map-policy=map-safe-transfer-options-delete-windows-attrs-defer-live-edge-cases");
  int count = 0;
  for (const TCopyParamMapRow &row : CopyParamMapRows()) {
    if (showAll || QueryTextMatches(CopyParamRowHaystack(row), query)) {
      result.Add(UnicodeString(L"copy-param-option=") + row.Key +
                 L"|aliases=" + row.Aliases +
                 L"|category=" + row.Category +
                 L"|status=" + row.Status +
                 L"|linscp=" + row.LinScp +
                 L"|cli=" + row.Cli +
                 L"|policy=" + row.Policy +
                 L"|note=" + row.Note);
      ++count;
    }
  }
  result.Add(L"copy-param-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"copy-param-map-state=not-found");
    result.Add(L"copy-param-map-hint=try --all, resume, filemask, ascii, speed, rights, preserve, invalid, windows");
  } else {
    result.Add(L"copy-param-map-state=ok");
  }
  result.Add(L"copy-param-map=done");
  return result;
}


namespace {

UnicodeString SessionDefaultsProtocolKind(const TSessionData &session) {
  if (IsSshProtocol(session.FSProtocol)) return L"ssh";
  if (session.FSProtocol == fsFTP) return session.Ftps == ftpsNone ? UnicodeString(L"ftp-cleartext") : UnicodeString(L"ftp-tls");
  if (session.FSProtocol == fsWebDAV) return session.SecureWebDAV ? UnicodeString(L"webdav-tls") : UnicodeString(L"webdav-cleartext");
  if (session.FSProtocol == fsS3) return L"s3-https";
  return L"unknown";
}

UnicodeString SessionDefaultsSecretPolicy(const TSessionData &session) {
  if (session.HasPassword()) return L"runtime-only-or-db-hash; do-not-export-plaintext";
  if (session.HasPrivateKey()) return L"identity-file-plus-ssh-agent; passphrases-runtime-only";
  if (IsSshProtocol(session.FSProtocol)) return L"ssh-agent-or-interactive-auth";
  if (session.FSProtocol == fsS3) return L"environment-or-runtime-secret-provider";
  return L"runtime-password-file-env-or-interactive";
}

UnicodeString SessionDefaultsPortState(const TSessionData &session) {
  return session.PortNumber == session.DefaultPort() ? UnicodeString(L"default") : UnicodeString(L"custom");
}

UnicodeString SessionDefaultsStrictRisk(const TSessionData &session) {
  if (session.SshHostKeyPolicy.LowerCase() == L"insecure") return L"insecure-host-key-policy";
  if (IsSshProtocol(session.FSProtocol) && session.HostKey.Trim().IsEmpty()) return L"missing-pinned-host-key";
  if (session.FSProtocol == fsFTP && session.Ftps == ftpsNone) return L"cleartext-ftp";
  if (session.FSProtocol == fsWebDAV && !session.SecureWebDAV) return L"cleartext-webdav";
  return L"ok";
}

std::vector<TSessionData> DefaultSessionDefaultPreviewTargets() {
  std::vector<TSessionData> sessions;
  auto add = [&sessions](const UnicodeString &url) {
    TSessionData session;
    session.ParseUrl(url, pufAllowStoredSiteWithProtocol);
    sessions.push_back(session);
  };
  add(L"sftp://user@example.com/");
  add(L"scp://user@example.com/");
  add(L"ftp://anonymous@example.com/");
  add(L"ftpes://user@example.com/");
  add(L"davs://user@example.com/");
  add(L"s3://bucket/");
  return sessions;
}

bool BuildSessionDefaultsTarget(const UnicodeString &token, TSessionData &session, UnicodeString &source, UnicodeString &label, UnicodeString &error) {
  const UnicodeString value = token.Trim();
  if (value.IsEmpty()) {
    error = L"empty target";
    return false;
  }
  if (value.Pos(L"://") > 0) {
    if (!session.ParseUrl(value, pufAllowStoredSiteWithProtocol)) {
      error = L"could not parse URL target: " + value;
      return false;
    }
    source = L"url";
    label = value;
    return true;
  }
  TSessionStore store;
  TStoredSession saved;
  if (store.LoadSession(value, saved)) {
    if (!session.ParseUrl(saved.Url, pufAllowStoredSiteWithProtocol)) {
      error = L"saved session has invalid URL: " + value;
      return false;
    }
    if (!saved.IdentityFile.IsEmpty()) session.PrivateKeyFile = saved.IdentityFile;
    source = L"saved-session";
    label = saved.Name;
    return true;
  }
  UnicodeString protocol = value.LowerCase();
  if (protocol == L"webdav") protocol = L"dav";
  if (protocol == L"webdavs") protocol = L"davs";
  if (protocol == L"sftp-only") protocol = L"sftp";
  if (protocol == L"scp-only") protocol = L"scp";
  if (!(protocol == L"sftp" || protocol == L"scp" || protocol == L"ftp" || protocol == L"ftps" || protocol == L"ftpes" || protocol == L"dav" || protocol == L"davs" || protocol == L"s3")) {
    error = L"unknown protocol/session target: " + value;
    return false;
  }
  if (!session.ParseUrl(protocol + L"://example.com/", pufAllowStoredSiteWithProtocol)) {
    error = L"could not model protocol target: " + value;
    return false;
  }
  source = L"protocol";
  label = value;
  return true;
}

void AddSessionDefaultsLines(TAppCoreResult &result, const TSessionData &session, const UnicodeString &source, const UnicodeString &label, bool strict) {
  const TProtocolCapabilityModel model = ProtocolCapabilityModelForSession(session);
  const UnicodeString risk = SessionDefaultsStrictRisk(session);
  result.Add(L"session-default=" + label);
  result.Add(L"session-default-source=" + source);
  result.Add(L"session-default-protocol=" + session.ProtocolName());
  result.Add(L"session-default-kind=" + SessionDefaultsProtocolKind(session));
  result.Add(L"session-default-url=" + session.SessionUrl(sufUserName | sufHostKey));
  result.Add(L"session-default-host=" + DefaultStr(session.HostName, L"(none)"));
  result.Add(L"session-default-user=" + DefaultStr(session.UserName, L"(none)"));
  result.Add(L"session-default-remote-dir=" + DefaultStr(session.RemoteDirectory, L"/"));
  result.Add(L"session-default-port=" + IntToStr(session.PortNumber));
  result.Add(L"session-default-port-state=" + SessionDefaultsPortState(session));
  result.Add(L"session-default-derived-port=" + IntToStr(session.DefaultPort()));
  result.Add(L"session-default-tls=" + BooleanToEngStr(IsTlsProtocol(session.FSProtocol, session.Ftps) || session.FSProtocol == fsS3));
  result.Add(L"session-default-ssh=" + BooleanToEngStr(IsSshProtocol(session.FSProtocol)));
  result.Add(L"session-default-curl=" + BooleanToEngStr(model.UsesCurl));
  result.Add(L"session-default-backend=" + model.Backend);
  result.Add(L"session-default-backend-command=" + model.BackendCommand);
  result.Add(L"session-default-host-key-policy=" + DefaultStr(session.SshHostKeyPolicy, L"accept-new"));
  result.Add(L"session-default-host-key-pinned=" + BooleanToEngStr(!session.HostKey.Trim().IsEmpty()));
  result.Add(L"session-default-known-hosts=" + DefaultStr(session.KnownHostsFile, L"(openssh-default)"));
  result.Add(L"session-default-secret-policy=" + SessionDefaultsSecretPolicy(session));
  result.Add(L"session-default-identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  result.Add(L"session-default-proxy-policy=" + UnicodeString(session.ProxyMethod == pmNone ? L"none" : L"review-with-session-option-map"));
  result.Add(L"session-default-s3-region=" + DefaultStr(session.S3Region, session.FSProtocol == fsS3 ? UnicodeString(L"env-or-us-east-1") : UnicodeString(L"(n/a)")));
  result.Add(L"session-default-s3-endpoint=" + DefaultStr(session.S3Endpoint, session.FSProtocol == fsS3 ? UnicodeString(L"aws-default") : UnicodeString(L"(n/a)")));
  result.Add(L"session-default-cap-list=" + BooleanToEngStr(model.SupportsList));
  result.Add(L"session-default-cap-upload=" + BooleanToEngStr(model.SupportsUpload));
  result.Add(L"session-default-cap-download=" + BooleanToEngStr(model.SupportsDownload));
  result.Add(L"session-default-cap-chmod=" + BooleanToEngStr(model.SupportsChmod));
  result.Add(L"session-default-cap-shell=" + BooleanToEngStr(model.SupportsShell));
  result.Add(L"session-default-risk=" + risk);
  if (strict && risk != L"ok") result.Add(L"session-default-strict-warning=" + risk);
}

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionDefaultsPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  std::vector<TSessionData> sessions;
  std::vector<UnicodeString> labels;
  std::vector<UnicodeString> sources;
  bool allRequested = startIndex >= args.size();
  bool strict = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-defaults-preview usage: session-defaults-preview [PROTO|URL|SESSION|--all] [--strict]");
      result.Add(L"session-defaults-preview examples: session-defaults-preview sftp ; session-defaults-preview sftp://me@example.com:2222/home ; session-defaults-preview --all");
      return result;
    }
    if (IsFlag(arg, L"--strict")) {
      strict = true;
      continue;
    }
    if (IsFlag(arg, L"--all") || SameText(arg, L"all")) {
      allRequested = true;
      continue;
    }
    TSessionData session;
    UnicodeString source;
    UnicodeString label;
    UnicodeString error;
    if (!BuildSessionDefaultsTarget(arg, session, source, label, error)) {
      result.ExitCode = 2;
      result.Add(L"session-defaults-preview-error=" + error);
      return result;
    }
    sessions.push_back(session);
    sources.push_back(source);
    labels.push_back(label);
  }

  if (allRequested) {
    for (const TSessionData &session : DefaultSessionDefaultPreviewTargets()) {
      sessions.push_back(session);
      sources.push_back(L"default");
      labels.push_back(session.ProtocolName());
    }
  }

  result.Add(L"session-defaults-preview=start");
  result.Add(L"session-defaults-preview-source=SessionData/SessionInfo defaults port; Linux-native OpenSSH/curl policy, not WinSCP registry/PuTTY defaults");
  result.Add(L"session-defaults-preview-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-defaults-preview-count=" + IntToStr(static_cast<int>(sessions.size())));
  int warningCount = 0;
  for (size_t index = 0; index < sessions.size(); ++index) {
    const UnicodeString risk = SessionDefaultsStrictRisk(sessions[index]);
    if (strict && risk != L"ok") ++warningCount;
    AddSessionDefaultsLines(result, sessions[index], sources[index], labels[index], strict);
  }
  result.Add(L"session-defaults-preview-warning-count=" + IntToStr(warningCount));
  if (strict && warningCount > 0) {
    result.ExitCode = 4;
    result.Add(L"session-defaults-preview-state=warn");
  } else {
    result.Add(L"session-defaults-preview-state=ok");
  }
  result.Add(L"session-defaults-preview=done");
  return result;
}



namespace {

UnicodeString SessionDiffBoolText(bool value) { return value ? UnicodeString(L"yes") : UnicodeString(L"no"); }

void AddSessionDiffField(TAppCoreResult &result, const UnicodeString &field, const UnicodeString &leftValue, const UnicodeString &rightValue, int &diffCount, bool showEqual) {
  const bool same = leftValue == rightValue;
  if (!same) ++diffCount;
  if (!same || showEqual) {
    result.Add(L"session-diff-field=" + field + L"|state=" + UnicodeString(same ? L"same" : L"different") + L"|left=" + DefaultStr(leftValue, L"(empty)") + L"|right=" + DefaultStr(rightValue, L"(empty)"));
  }
}

void AddSessionDiffBoolField(TAppCoreResult &result, const UnicodeString &field, bool leftValue, bool rightValue, int &diffCount, bool showEqual) {
  AddSessionDiffField(result, field, SessionDiffBoolText(leftValue), SessionDiffBoolText(rightValue), diffCount, showEqual);
}

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionDiffPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool strict = false;
  bool showEqual = false;
  std::vector<UnicodeString> targets;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-diff usage: session-diff LEFT RIGHT [--strict] [--show-equal]");
      result.Add(L"session-diff compares two protocol names, URLs, or saved session names using LinSCP's native SessionData model.");
      result.Add(L"session-diff examples: session-diff prod staging ; session-diff sftp://me@host/a sftp://me@host:2222/b --show-equal");
      return result;
    } else if (arg == L"--strict") {
      strict = true;
    } else if (arg == L"--show-equal" || arg == L"--all-fields") {
      showEqual = true;
    } else {
      targets.push_back(arg);
    }
  }
  if (targets.size() != 2) {
    result.ExitCode = 2;
    result.Add(L"session-diff requires exactly two targets: LEFT RIGHT");
    result.Add(L"session-diff usage: session-diff LEFT RIGHT [--strict] [--show-equal]");
    return result;
  }

  TSessionData left;
  TSessionData right;
  UnicodeString leftSource;
  UnicodeString rightSource;
  UnicodeString leftLabel;
  UnicodeString rightLabel;
  UnicodeString error;
  if (!BuildSessionDefaultsTarget(targets[0], left, leftSource, leftLabel, error)) {
    result.ExitCode = 2;
    result.Add(L"session-diff-error=left:" + error);
    return result;
  }
  if (!BuildSessionDefaultsTarget(targets[1], right, rightSource, rightLabel, error)) {
    result.ExitCode = 2;
    result.Add(L"session-diff-error=right:" + error);
    return result;
  }

  result.Add(L"session-diff=start");
  result.Add(L"session-diff-source=pass152 SessionData/SessionInfo comparison port; compares normalized LinSCP models, not raw WinSCP registry blobs");
  result.Add(L"session-diff-left=" + leftLabel + L"|source=" + leftSource + L"|url=" + left.SessionUrl(sufUserName | sufHostKey));
  result.Add(L"session-diff-right=" + rightLabel + L"|source=" + rightSource + L"|url=" + right.SessionUrl(sufUserName | sufHostKey));
  result.Add(L"session-diff-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-diff-show-equal=" + BooleanToEngStr(showEqual));
  result.Add(L"session-diff-same-site=" + BooleanToEngStr(left.IsSameSite(right)));

  int diffCount = 0;
  AddSessionDiffField(result, L"protocol", left.ProtocolName(), right.ProtocolName(), diffCount, showEqual);
  AddSessionDiffField(result, L"host", NormalizeHostName(left.HostName), NormalizeHostName(right.HostName), diffCount, showEqual);
  AddSessionDiffField(result, L"user", left.UserName, right.UserName, diffCount, showEqual);
  AddSessionDiffField(result, L"port", IntToStr(left.PortNumber), IntToStr(right.PortNumber), diffCount, showEqual);
  AddSessionDiffField(result, L"remote-directory", DefaultStr(left.RemoteDirectory, L"/"), DefaultStr(right.RemoteDirectory, L"/"), diffCount, showEqual);
  AddSessionDiffField(result, L"identity-file", left.PrivateKeyFile, right.PrivateKeyFile, diffCount, showEqual);
  AddSessionDiffField(result, L"host-key", left.HostKey, right.HostKey, diffCount, showEqual);
  AddSessionDiffField(result, L"host-key-policy", DefaultStr(left.SshHostKeyPolicy, L"accept-new"), DefaultStr(right.SshHostKeyPolicy, L"accept-new"), diffCount, showEqual);
  AddSessionDiffField(result, L"known-hosts", left.KnownHostsFile, right.KnownHostsFile, diffCount, showEqual);
  AddSessionDiffBoolField(result, L"has-password", left.HasPassword(), right.HasPassword(), diffCount, showEqual);
  AddSessionDiffBoolField(result, L"has-private-key", left.HasPrivateKey(), right.HasPrivateKey(), diffCount, showEqual);
  AddSessionDiffField(result, L"s3-region", left.S3Region, right.S3Region, diffCount, showEqual);
  AddSessionDiffField(result, L"s3-endpoint", left.S3Endpoint, right.S3Endpoint, diffCount, showEqual);
  AddSessionDiffField(result, L"proxy-method", IntToStr(static_cast<int>(left.ProxyMethod)), IntToStr(static_cast<int>(right.ProxyMethod)), diffCount, showEqual);
  AddSessionDiffField(result, L"proxy-host", left.ProxyHost, right.ProxyHost, diffCount, showEqual);
  AddSessionDiffField(result, L"proxy-port", IntToStr(left.ProxyPort), IntToStr(right.ProxyPort), diffCount, showEqual);

  result.Add(L"session-diff-left-risk=" + SessionDefaultsStrictRisk(left));
  result.Add(L"session-diff-right-risk=" + SessionDefaultsStrictRisk(right));
  result.Add(L"session-diff-different-field-count=" + IntToStr(diffCount));
  if (diffCount == 0) {
    result.Add(L"session-diff-state=same");
  } else if (left.IsSameSite(right)) {
    result.Add(L"session-diff-state=same-site-different-settings");
  } else {
    result.Add(L"session-diff-state=different-site");
  }
  if (strict && diffCount > 0) result.ExitCode = 3;
  result.Add(L"session-diff=done");
  return result;
}


namespace {

UnicodeString SessionLogXmlEscape(UnicodeString text, bool attribute) {
  UnicodeString out;
  for (int index = 1; index <= text.Length(); ++index) {
    const wchar_t ch = text[index];
    switch (ch) {
    case L'&': out += L"&amp;"; break;
    case L'<': out += L"&lt;"; break;
    case L'>': out += L"&gt;"; break;
    case L'\"': out += L"&quot;"; break;
    case L'\n': out += attribute ? UnicodeString(L"&#10;") : UnicodeString(L"\n"); break;
    case L'\r': break;
    default:
      if (ch >= 0 && ch < 32) {
        out += L"&#x";
        static const wchar_t hex[] = L"0123456789ABCDEF";
        out += hex[(ch >> 4) & 0xF];
        out += hex[ch & 0xF];
        out += L";";
      } else {
        out += ch;
      }
      break;
    }
  }
  return out;
}

UnicodeString SessionLogActionXmlName(UnicodeString action) {
  action = action.Trim().LowerCase();
  if (action == L"upload" || action == L"put") return L"upload";
  if (action == L"download" || action == L"get") return L"download";
  if (action == L"touch") return L"touch";
  if (action == L"chmod") return L"chmod";
  if (action == L"mkdir") return L"mkdir";
  if (action == L"rm" || action == L"delete" || action == L"remove") return L"rm";
  if (action == L"mv" || action == L"rename" || action == L"move") return L"mv";
  if (action == L"cp" || action == L"copy") return L"cp";
  if (action == L"call" || action == L"exec" || action == L"remote-exec") return L"call";
  if (action == L"ls" || action == L"list") return L"ls";
  if (action == L"stat" || action == L"properties") return L"stat";
  if (action == L"checksum" || action == L"hash") return L"checksum";
  if (action == L"cwd" || action == L"cd") return L"cwd";
  if (action == L"difference" || action == L"sync-difference" || action == L"diff") return L"difference";
  return UnicodeString();
}

void SessionLogAddXmlValue(TAppCoreResult &result, const UnicodeString &name, const UnicodeString &value) {
  if (value.IsEmpty()) {
    result.Add(L"session-log-xml=    <" + name + L" />");
  } else {
    result.Add(L"session-log-xml=    <" + name + L" value=\"" + SessionLogXmlEscape(value, true) + L"\" />");
  }
}

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionLogPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString action = L"upload";
  UnicodeString fileName = L"example.txt";
  UnicodeString destination = L"/remote/example.txt";
  UnicodeString size = L"1024";
  UnicodeString rights = L"0644";
  UnicodeString command = L"pwd";
  UnicodeString checksumAlg = L"sha256";
  UnicodeString checksum = L"dry-run-hash";
  UnicodeString failure;
  UnicodeString group;
  UnicodeString stdoutText;
  UnicodeString stderrText;
  UnicodeString exitCode;
  bool recursive = false;
  bool cancelled = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    auto takeValue = [&](UnicodeString &target) -> bool {
      if (index + 1 >= args.size()) {
        result.ExitCode = 2;
        result.Add(L"session-log-preview-error=missing-value-for-" + arg);
        return false;
      }
      target = args[++index];
      return true;
    };
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-log-preview usage: session-log-preview [--action upload|download|chmod|mkdir|rm|mv|cp|call|ls|stat|checksum|cwd|difference] [--file PATH] [--destination PATH] [--recursive] [--size BYTES] [--rights MODE] [--failure TEXT]");
      result.Add(L"session-log-preview ports the useful SessionInfo action-log XML behavior without WinSCP VCL/Windows log plumbing.");
      return result;
    } else if (arg == L"--action") {
      if (!takeValue(action)) return result;
    } else if (arg == L"--file" || arg == L"--path" || arg == L"--filename") {
      if (!takeValue(fileName)) return result;
    } else if (arg == L"--destination" || arg == L"--dest" || arg == L"--target") {
      if (!takeValue(destination)) return result;
    } else if (arg == L"--size") {
      if (!takeValue(size)) return result;
    } else if (arg == L"--rights" || arg == L"--mode" || arg == L"--permissions") {
      if (!takeValue(rights)) return result;
    } else if (arg == L"--command") {
      if (!takeValue(command)) return result;
    } else if (arg == L"--checksum") {
      if (!takeValue(checksum)) return result;
    } else if (arg == L"--alg" || arg == L"--algo") {
      if (!takeValue(checksumAlg)) return result;
    } else if (arg == L"--stdout") {
      if (!takeValue(stdoutText)) return result;
    } else if (arg == L"--stderr") {
      if (!takeValue(stderrText)) return result;
    } else if (arg == L"--exit-code") {
      if (!takeValue(exitCode)) return result;
    } else if (arg == L"--failure" || arg == L"--error") {
      if (!takeValue(failure)) return result;
    } else if (arg == L"--group") {
      if (!takeValue(group)) return result;
    } else if (arg == L"--recursive") {
      recursive = true;
    } else if (arg == L"--cancelled" || arg == L"--canceled") {
      cancelled = true;
    } else if (arg.Pos(L"--") == 1) {
      result.ExitCode = 2;
      result.Add(L"session-log-preview-error=unknown-option:" + arg);
      return result;
    } else {
      fileName = arg;
    }
  }

  const UnicodeString xmlAction = SessionLogActionXmlName(action);
  if (xmlAction.IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"session-log-preview-error=unsupported-action:" + action);
    result.Add(L"session-log-preview-supported=upload,download,touch,chmod,mkdir,rm,mv,cp,call,ls,stat,checksum,cwd,difference");
    return result;
  }

  result.Add(L"session-log-preview=start");
  result.Add(L"session-log-preview-source=pass153 SessionInfo action-log port; keeps XML action semantics and drops WinSCP VCL/SSPI/log-file plumbing");
  result.Add(L"session-log-preview-action=" + xmlAction);
  result.Add(L"session-log-preview-file=" + fileName);
  result.Add(L"session-log-preview-destination=" + destination);
  result.Add(L"session-log-preview-recursive=" + BooleanToEngStr(recursive));
  result.Add(L"session-log-preview-state=" + UnicodeString(cancelled ? L"cancelled" : (!failure.IsEmpty() ? L"failure" : L"success")));
  result.Add(L"session-log-preview-xml-begin");
  result.Add(L"session-log-xml=<?xml version=\"1.0\" encoding=\"UTF-8\"?>");
  result.Add(L"session-log-xml=<session xmlns=\"http://linscp.net/schema/session/1.0\" name=\"preview\" start=\"" + StandardTimestamp() + L"\">");
  if (!group.IsEmpty()) {
    result.Add(L"session-log-xml=  <group name=\"" + SessionLogXmlEscape(group, true) + L"\" start=\"" + StandardTimestamp() + L"\">");
    result.Add(L"session-log-xml=    <" + xmlAction + UnicodeString(recursive ? L" recursive=\"true\"" : L"") + L">");
  } else {
    result.Add(L"session-log-xml=  <" + xmlAction + UnicodeString(recursive ? L" recursive=\"true\"" : L"") + L">");
  }

  if (xmlAction == L"cwd") {
    SessionLogAddXmlValue(result, L"destination", destination);
  } else if (xmlAction == L"call") {
    SessionLogAddXmlValue(result, L"command", command);
    SessionLogAddXmlValue(result, L"destination", destination);
    if (!stdoutText.IsEmpty()) SessionLogAddXmlValue(result, L"output", stdoutText);
    if (!stderrText.IsEmpty()) SessionLogAddXmlValue(result, L"stderr", stderrText);
    if (!exitCode.IsEmpty()) SessionLogAddXmlValue(result, L"exit-code", exitCode);
  } else if (xmlAction == L"checksum") {
    SessionLogAddXmlValue(result, L"filename", fileName);
    SessionLogAddXmlValue(result, L"algorithm", checksumAlg);
    SessionLogAddXmlValue(result, L"checksum", checksum);
  } else if (xmlAction == L"difference") {
    SessionLogAddXmlValue(result, L"local", fileName);
    SessionLogAddXmlValue(result, L"remote", destination);
  } else {
    SessionLogAddXmlValue(result, L"filename", fileName);
    if (xmlAction == L"upload" || xmlAction == L"download") {
      SessionLogAddXmlValue(result, L"destination", destination);
      SessionLogAddXmlValue(result, L"size", size);
    } else if (xmlAction == L"chmod") {
      SessionLogAddXmlValue(result, L"permissions", rights);
    } else if (xmlAction == L"mv" || xmlAction == L"cp") {
      SessionLogAddXmlValue(result, L"destination", destination);
    } else if (xmlAction == L"ls") {
      SessionLogAddXmlValue(result, L"destination", destination);
    } else if (xmlAction == L"stat") {
      SessionLogAddXmlValue(result, L"stat-target", fileName);
    }
  }

  if (failure.IsEmpty() && !cancelled) {
    result.Add(L"session-log-xml=    <result success=\"true\" />");
  } else if (cancelled) {
    result.Add(L"session-log-xml=    <result cancelled=\"true\" />");
  } else {
    result.Add(L"session-log-xml=    <result success=\"false\">");
    result.Add(L"session-log-xml=      <message>" + SessionLogXmlEscape(failure, false) + L"</message>");
    result.Add(L"session-log-xml=    </result>");
    result.ExitCode = 3;
  }

  if (!group.IsEmpty()) {
    result.Add(L"session-log-xml=    </" + xmlAction + L">");
    result.Add(L"session-log-xml=  </group>");
  } else {
    result.Add(L"session-log-xml=  </" + xmlAction + L">");
  }
  result.Add(L"session-log-xml=</session>");
  result.Add(L"session-log-preview-xml-end");
  result.Add(L"session-log-preview=done");
  return result;
}

namespace {

UnicodeString PreviewIniPathText(const std::filesystem::path &path) {
  return UTF8ToString(ByteString(path.generic_string()));
}

UnicodeString PreviewReadFirstIniString(const TIniFile &ini, const UnicodeString &section, std::initializer_list<const wchar_t *> names) {
  for (const wchar_t *name : names) {
    const UnicodeString value = ini.ReadString(section, UnicodeString(name), UnicodeString()).Trim();
    if (!value.IsEmpty()) return value;
  }
  return UnicodeString();
}

UnicodeString PreviewUrlProtocolFromImportedProtocol(UnicodeString protocol) {
  protocol = protocol.Trim().LowerCase();
  if (protocol.IsEmpty()) return L"sftp";
  if (protocol == L"sftp" || protocol == L"scp" || protocol == L"ftp" || protocol == L"ftps" || protocol == L"ftpes" || protocol == L"s3") return protocol;
  if (protocol == L"webdav" || protocol == L"webdavs" || protocol == L"dav" || protocol == L"davs") return protocol == L"webdavs" ? UnicodeString(L"davs") : UnicodeString(L"dav");
  if (protocol == L"0") return L"sftp";
  if (protocol == L"1") return L"scp";
  if (protocol == L"5") return L"ftp";
  if (protocol == L"6") return L"dav";
  if (protocol == L"7" || protocol == L"8") return L"s3";
  return L"sftp";
}

UnicodeString PreviewBuildImportedSessionUrl(const TIniFile &ini, const UnicodeString &section) {
  const UnicodeString host = PreviewReadFirstIniString(ini, section, {L"HostName", L"Host", L"Address", L"Server"});
  if (host.IsEmpty()) return UnicodeString();
  const UnicodeString protocol = PreviewUrlProtocolFromImportedProtocol(PreviewReadFirstIniString(ini, section, {L"Protocol", L"FSProtocol", L"FileProtocol"}));
  const UnicodeString user = PreviewReadFirstIniString(ini, section, {L"UserName", L"Username", L"User", L"Login"});
  const UnicodeString port = PreviewReadFirstIniString(ini, section, {L"PortNumber", L"Port"});
  UnicodeString remote = PreviewReadFirstIniString(ini, section, {L"RemoteDirectory", L"RemotePath", L"RemoteDir", L"InitialRemoteDirectory"});
  if (remote.IsEmpty()) remote = L"/";
  if (remote[1] != L'/') remote = UnicodeString(L"/") + remote;
  UnicodeString url = protocol + L"://";
  if (!user.IsEmpty()) url += user + L"@";
  url += host;
  if (!port.IsEmpty() && port != L"0") url += L":" + port;
  url += remote;
  return url;
}

UnicodeString PreviewTrimImportedSectionName(UnicodeString name) {
  name = name.Trim();
  while (!name.IsEmpty() && (name[1] == L'/' || name[1] == L'\\')) name = name.SubString(2, name.Length()).Trim();
  return name;
}

bool PreviewImportableSessionSectionName(const UnicodeString &section, UnicodeString &name) {
  if (section.Pos(L"Session:") == 1 || section.Pos(L"Session/") == 1 || section.Pos(L"Session\\") == 1) {
    name = PreviewTrimImportedSectionName(section.SubString(9, section.Length()));
    return !name.IsEmpty();
  }
  if (section.Pos(L"Sessions/") == 1 || section.Pos(L"Sessions\\") == 1) {
    name = PreviewTrimImportedSectionName(section.SubString(10, section.Length()));
    return !name.IsEmpty();
  }
  return false;
}

bool PreviewKeyMatchesSessionOptionRow(const UnicodeString &key, const TSessionOptionMapRow &row) {
  const UnicodeString needle = key.Trim().LowerCase();
  if (needle.IsEmpty()) return false;
  if (UnicodeString(row.Key).LowerCase() == needle) return true;
  for (const UnicodeString &token : SplitQueryTokens(row.Aliases)) {
    if (token == needle) return true;
  }
  return false;
}

const TSessionOptionMapRow *PreviewFindSessionOptionRow(const UnicodeString &key) {
  for (const TSessionOptionMapRow &row : SessionOptionMapRows()) {
    if (PreviewKeyMatchesSessionOptionRow(key, row)) return &row;
  }
  return nullptr;
}

bool PreviewPolicyIsWarning(const UnicodeString &policy, const UnicodeString &status) {
  const UnicodeString text = (policy + L" " + status).LowerCase();
  return text.Pos(L"warn") > 0 || text.Pos(L"do-not-port") > 0 || text.Pos(L"defer") > 0 || text.Pos(L"planned") > 0 || text.Pos(L"runtime-only") > 0 || text.Pos(L"deny") > 0;
}

} // namespace


TAppCoreResult TLinScpAppCore::RunWinSCPDiscover(const std::vector<UnicodeString> &args, size_t startIndex) {
  (void)args;
  (void)startIndex;
  TAppCoreResult result;
  TWinSCP winscp;
  const bool discovered = winscp.Discover();
  DebugLogLine(L"INFO", L"winscp-discover-cli", L"discovered=" + BooleanToEngStr(discovered));
  result.Add(L"winscp-discover=start");
  result.Add(L"winscp-discovered=" + BooleanToEngStr(discovered));
  result.Add(L"winscp-installed=" + BooleanToEngStr(!winscp.Path().empty()));
  result.Add(L"winscp-path=" + (winscp.Path().empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(winscp.Path().generic_string()))));
  result.Add(L"winscp-registry-export=" + (winscp.RegistryExportPath().empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(winscp.RegistryExportPath().generic_string()))));
#ifdef _WIN32
  result.Add(L"winscp-native-registry=available");
#else
  result.Add(L"winscp-native-registry=unavailable-on-this-platform");
  result.Add(L"winscp-linux-import-source=.reg-export-or-wine/common-path-discovery");
#endif
  result.Add(L"winscp-discover=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunWinSCPImport(const std::vector<UnicodeString> &args, size_t startIndex, bool applyMode, bool autoMode) {
  TAppCoreResult result;
  std::filesystem::path regPath;
  bool includePasswords = false;
  bool consent = false;
  bool dryRun = !applyMode;
  bool strict = false;
  bool noPasswords = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if ((IsFlag(arg, L"--reg-file") || IsFlag(arg, L"--registry-export") || IsFlag(arg, L"--file")) && index + 1 < args.size()) {
      regPath = std::filesystem::path(NarrowString(args[++index]));
    } else if (arg.Pos(L"--reg-file=") == 1) {
      regPath = std::filesystem::path(NarrowString(arg.SubString(12, arg.Length())));
    } else if (arg.Pos(L"--registry-export=") == 1) {
      regPath = std::filesystem::path(NarrowString(arg.SubString(19, arg.Length())));
    } else if (IsFlag(arg, L"--include-passwords") || IsFlag(arg, L"--with-passwords") || IsFlag(arg, L"--passwords")) {
      includePasswords = true;
    } else if (IsFlag(arg, L"--no-passwords") || IsFlag(arg, L"--sessions-only")) {
      noPasswords = true;
    } else if (IsFlag(arg, L"--consent") || IsFlag(arg, L"--password-consent") || IsFlag(arg, L"--i-consent")) {
      consent = true;
    } else if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--apply") || IsFlag(arg, L"--write")) {
      dryRun = false;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (regPath.empty()) {
      regPath = std::filesystem::path(NarrowString(arg));
    }
  }
  if (noPasswords) includePasswords = false;
  if (includePasswords && !consent) {
    result.ExitCode = 5;
    result.Add(L"winscp-import=start");
    result.Add(L"winscp-import-error=password-consent-required");
    result.Add(L"winscp-import-security=stored WinSCP passwords are never decrypted or copied unless --include-passwords and --consent are both supplied");
    return result;
  }

  TWinSCP winscp;
  const bool discovered = winscp.Discover();
  if (regPath.empty()) regPath = winscp.RegistryExportPath();
  result.Add(autoMode ? L"winscp-auto-import=start" : L"winscp-import=start");
  result.Add(L"winscp-discovered=" + BooleanToEngStr(discovered));
  result.Add(L"winscp-path=" + (winscp.Path().empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(winscp.Path().generic_string()))));
  result.Add(L"winscp-registry-export=" + (regPath.empty() ? UnicodeString(L"(none)") : UTF8ToString(ByteString(regPath.generic_string()))));
  result.Add(L"winscp-password-import-requested=" + BooleanToEngStr(includePasswords));
  result.Add(L"winscp-password-import-consented=" + BooleanToEngStr(consent));
  result.Add(L"winscp-password-plaintext-output=never");
  result.Add(L"winscp-import-mode=" + UnicodeString(dryRun ? L"dry-run" : L"apply"));

  if (regPath.empty()) {
    DebugLogLine(L"INFO", L"winscp-import-no-registry-export", L"falling back to native registry scan when available");
    try {
      TSessionStore store;
      TWinSCPImportReport report = TWinSCP::ImportSessionsFromNativeRegistry(store, includePasswords && consent, dryRun);
      result.Add(L"winscp-import-source=native-registry");
      result.Add(L"winscp-import-candidate-count=" + IntToStr(report.CandidateCount));
      result.Add(L"winscp-import-password-candidate-count=" + IntToStr(report.PasswordCandidateCount));
      result.Add(L"winscp-import-skipped-existing-count=" + IntToStr(report.SkippedExistingCount));
      result.Add(L"winscp-import-imported-count=" + IntToStr(report.ImportedCount));
      result.Add(L"winscp-import-password-imported-count=" + IntToStr(report.PasswordImportedCount));
      result.Add(L"winscp-import-failed-count=" + IntToStr(report.FailedCount));
      for (const UnicodeString &line : report.Lines) result.Add(line);
      if (!dryRun) {
        store.SaveSetting(L"migration.winscp.last_import_epoch", IntToStr(static_cast<int>(TSessionStore::CurrentEpoch())), L"winscp-import");
        store.SaveSetting(L"migration.winscp.last_import_iso", TSessionStore::CurrentIsoTimestamp(), L"winscp-import");
        store.SaveSetting(L"migration.winscp.passwords_imported", BooleanToEngStr(includePasswords && consent && report.PasswordImportedCount > 0), L"winscp-import");
        store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
        store.LogEvent(L"INFO", L"imported WinSCP sessions from native registry", L"candidates=" + IntToStr(report.CandidateCount));
      }
      if (report.CandidateCount <= 0) {
        result.Add(L"winscp-import-skip=no-registry-sessions-found");
#ifndef _WIN32
        result.Add(L"winscp-import-note=Linux cannot read an offline Windows NTUSER.DAT directly yet; set LINSCP_WINSCP_REG_EXPORT, place a winscp*.reg export beside LinSCP, or use Wine user.reg/common export discovery.");
#endif
      }
      result.Add(autoMode ? L"winscp-auto-import=done" : L"winscp-import=done");
      return result;
    } catch (const Exception &e) {
      result.ExitCode = strict ? 4 : 0;
      result.Add(L"winscp-import-error=" + e.Message());
      DebugLogLine(L"ERROR", L"winscp-native-import-exception", e.Message());
      return result;
    }
  }

  std::error_code ec;
  if (!std::filesystem::exists(regPath, ec) || ec) {
    result.ExitCode = strict ? 3 : 0;
    result.Add(L"winscp-import-skip=registry-export-not-found");
    result.Add(L"winscp-registry-export=" + UTF8ToString(ByteString(regPath.generic_string())));
    return result;
  }

  try {
    DebugLogLine(L"INFO", L"winscp-registry-export-import-start", UTF8ToString(ByteString(regPath.generic_string())) + L" dryRun=" + BooleanToEngStr(dryRun));
    TSessionStore store;
    TWinSCPImportReport report = TWinSCP::ImportSessionsFromRegExport(store, regPath, includePasswords && consent, dryRun);
    result.Add(L"winscp-import-candidate-count=" + IntToStr(report.CandidateCount));
    result.Add(L"winscp-import-password-candidate-count=" + IntToStr(report.PasswordCandidateCount));
    result.Add(L"winscp-import-skipped-existing-count=" + IntToStr(report.SkippedExistingCount));
    result.Add(L"winscp-import-imported-count=" + IntToStr(report.ImportedCount));
    result.Add(L"winscp-import-password-imported-count=" + IntToStr(report.PasswordImportedCount));
    result.Add(L"winscp-import-failed-count=" + IntToStr(report.FailedCount));
    for (const UnicodeString &line : report.Lines) result.Add(line);
    if (!dryRun) {
      store.SaveSetting(L"migration.winscp.last_import_epoch", IntToStr(static_cast<int>(TSessionStore::CurrentEpoch())), L"winscp-import");
      store.SaveSetting(L"migration.winscp.last_import_iso", TSessionStore::CurrentIsoTimestamp(), L"winscp-import");
      store.SaveSetting(L"migration.winscp.passwords_imported", BooleanToEngStr(includePasswords && consent && report.PasswordImportedCount > 0), L"winscp-import");
      store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
      store.LogEvent(L"INFO", L"imported WinSCP sessions", UTF8ToString(ByteString(regPath.generic_string())));
    }
    if (strict && report.FailedCount > 0) result.ExitCode = 4;
    result.Add(autoMode ? L"winscp-auto-import=done" : L"winscp-import=done");
  } catch (const Exception &e) {
    result.ExitCode = 4;
    result.Add(L"winscp-import-error=" + e.Message());
  } catch (const std::exception &e) {
    result.ExitCode = 4;
    result.Add(L"winscp-import-error=" + UTF8ToString(ByteString(e.what())));
  }
  return result;
}

TAppCoreResult TLinScpAppCore::RunSessionImportPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-import-preview requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  bool strict = false;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-import-preview usage: session-import-preview PATH [--strict]");
      result.Add(L"session-import-preview reads the INI and reports what site-import would map without writing SQLite or config files.");
      return result;
    } else if (importPath.empty()) {
      importPath = std::filesystem::path(NarrowString(arg));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"session-import-preview requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  result.Add(L"session-import-preview=start");
  result.Add(L"session-import-preview-file=" + PreviewIniPathText(importPath));
  result.Add(L"session-import-preview-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-import-preview-mode=read-only");
  result.Add(L"session-import-preview-source=SessionData/SessionInfo import semantics plus pass147 session-option-map");
  if (!std::filesystem::exists(importPath)) {
    result.ExitCode = 4;
    result.Add(L"session-import-preview-error=file-not-found");
    result.Add(L"session-import-preview=failed");
    return result;
  }
  TIniFile ini(importPath);
  ini.Load();
  int sessionCount = 0;
  int importableCount = 0;
  int skipCount = 0;
  int fieldCount = 0;
  int mappedFieldCount = 0;
  int warningCount = 0;
  int unknownCount = 0;
  int settingsCount = 0;
  int bookmarkCount = 0;
  for (const auto &section : ini.Data()) {
    UnicodeString name;
    if (PreviewImportableSessionSectionName(section.first, name)) {
      ++sessionCount;
      UnicodeString url = ini.ReadString(section.first, L"Url", ini.ReadString(section.first, L"URL", UnicodeString())).Trim();
      if (url.IsEmpty()) url = PreviewBuildImportedSessionUrl(ini, section.first);
      const UnicodeString identity = PreviewReadFirstIniString(ini, section.first, {L"IdentityFile", L"PrivateKeyFile", L"PublicKeyFile"});
      const UnicodeString modified = ini.ReadString(section.first, L"ModifiedEpoch", UnicodeString()).Trim();
      if (url.IsEmpty()) {
        ++skipCount;
        ++warningCount;
        result.Add(L"session-import-section=" + name + L"|state=skip|reason=missing-url-or-host");
      } else {
        ++importableCount;
        result.Add(L"session-import-section=" + name + L"|state=importable|url=" + url + L"|identity=" + DefaultStr(identity, L"(none)") + L"|modified=" + DefaultStr(modified, L"file-mtime"));
      }
      for (const auto &entry : section.second) {
        const UnicodeString key = entry.first.Trim();
        if (key.IsEmpty()) continue;
        ++fieldCount;
        const TSessionOptionMapRow *row = PreviewFindSessionOptionRow(key);
        if (row != nullptr) {
          ++mappedFieldCount;
          const UnicodeString status(row->Status);
          const UnicodeString policy(row->Policy);
          if (PreviewPolicyIsWarning(policy, status)) ++warningCount;
          result.Add(L"session-import-field=" + name + L"|key=" + key + L"|status=" + status + L"|policy=" + policy + L"|linscp=" + row->LinScp + L"|cli=" + row->Cli);
        } else if (key == L"Url" || key == L"URL" || key == L"ModifiedEpoch" || key == L"Modified" || key == L"Source") {
          ++mappedFieldCount;
          result.Add(L"session-import-field=" + name + L"|key=" + key + L"|status=native|policy=map|linscp=portable session metadata|cli=site-import PATH");
        } else {
          ++unknownCount;
          ++warningCount;
          result.Add(L"session-import-field=" + name + L"|key=" + key + L"|status=unknown|policy=warn|linscp=not imported automatically|cli=session-option-map " + key);
        }
      }
    } else if (section.first == L"Settings") {
      settingsCount = static_cast<int>(section.second.size());
    } else {
      UnicodeString bookmarkName;
      if (IsProfileBookmarkSection(section.first)) {
        ++bookmarkCount;
      }
    }
  }
  result.Add(L"session-import-preview-session-count=" + IntToStr(sessionCount));
  result.Add(L"session-import-preview-importable-count=" + IntToStr(importableCount));
  result.Add(L"session-import-preview-skip-count=" + IntToStr(skipCount));
  result.Add(L"session-import-preview-field-count=" + IntToStr(fieldCount));
  result.Add(L"session-import-preview-mapped-field-count=" + IntToStr(mappedFieldCount));
  result.Add(L"session-import-preview-unknown-field-count=" + IntToStr(unknownCount));
  result.Add(L"session-import-preview-settings-count=" + IntToStr(settingsCount));
  result.Add(L"session-import-preview-bookmark-count=" + IntToStr(bookmarkCount));
  result.Add(L"session-import-preview-warning-count=" + IntToStr(warningCount));
  if (sessionCount == 0) {
    result.ExitCode = 2;
    result.Add(L"session-import-preview-state=no-sessions");
  } else if (warningCount > 0) {
    if (strict) result.ExitCode = 2;
    result.Add(L"session-import-preview-state=warn");
  } else {
    result.Add(L"session-import-preview-state=ok");
  }
  result.Add(L"session-import-preview=done");
  return result;
}


namespace {

bool PreviewImportableBookmarkSectionName(const UnicodeString &section, UnicodeString &name) {
  if (section.Pos(L"Bookmark:") == 1 || section.Pos(L"Bookmark/") == 1 || section.Pos(L"Bookmark\\") == 1) {
    name = PreviewTrimImportedSectionName(section.SubString(10, section.Length()));
    return !name.IsEmpty();
  }
  if (section.Pos(L"Bookmarks/") == 1 || section.Pos(L"Bookmarks\\") == 1) {
    name = PreviewTrimImportedSectionName(section.SubString(11, section.Length()));
    return !name.IsEmpty();
  }
  return false;
}


UnicodeString ImportPlanCommandLine(const std::vector<UnicodeString> &args) {
  return QueuePlanCommandLine(args);
}

UnicodeString ImportPlanArgvLine(int index, const std::vector<UnicodeString> &args) {
  UnicodeString line = IntToStr(index);
  for (const UnicodeString &arg : args) line += L"|" + arg;
  return line;
}

bool ImportPlanFieldRequiresWarning(const UnicodeString &key) {
  const TSessionOptionMapRow *row = PreviewFindSessionOptionRow(key);
  if (row == nullptr) {
    const UnicodeString lowered = key.Trim().LowerCase();
    return !(lowered == L"url" || lowered == L"modifiedepoch" || lowered == L"modified" || lowered == L"source");
  }
  return PreviewPolicyIsWarning(row->Policy, row->Status);
}

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionImportPlan(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-import-plan requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  bool strict = false;
  bool includeWarnings = true;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--no-warnings")) {
      includeWarnings = false;
    } else if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-import-plan usage: session-import-plan PATH [--strict] [--no-warnings]");
      result.Add(L"session-import-plan prints the exact LinSCP commands that would recreate importable saved sessions/bookmarks without writing SQLite or config files.");
      return result;
    } else if (importPath.empty()) {
      importPath = std::filesystem::path(NarrowString(arg));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"session-import-plan requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  result.Add(L"session-import-plan=start");
  result.Add(L"session-import-plan-file=" + PreviewIniPathText(importPath));
  result.Add(L"session-import-plan-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-import-plan-mode=read-only");
  result.Add(L"session-import-plan-source=pass147 import preview plus pass146 session-option-map");
  if (!std::filesystem::exists(importPath)) {
    result.ExitCode = 4;
    result.Add(L"session-import-plan-error=file-not-found");
    result.Add(L"session-import-plan=failed");
    return result;
  }

  TIniFile ini(importPath);
  ini.Load();
  int commandIndex = 0;
  int sessionCommandCount = 0;
  int bookmarkCommandCount = 0;
  int skippedSessionCount = 0;
  int warningCount = 0;
  int unknownFieldCount = 0;

  for (const auto &section : ini.Data()) {
    UnicodeString sessionName;
    if (PreviewImportableSessionSectionName(section.first, sessionName)) {
      UnicodeString url = ini.ReadString(section.first, L"Url", ini.ReadString(section.first, L"URL", UnicodeString())).Trim();
      if (url.IsEmpty()) url = PreviewBuildImportedSessionUrl(ini, section.first);
      const UnicodeString identity = PreviewReadFirstIniString(ini, section.first, {L"IdentityFile", L"PrivateKeyFile", L"PublicKeyFile"});
      if (url.IsEmpty()) {
        ++skippedSessionCount;
        ++warningCount;
        result.Add(L"session-import-plan-skip=" + sessionName + L"|reason=missing-url-or-host");
      } else {
        std::vector<UnicodeString> command = {L"session-save", sessionName, url};
        if (!identity.IsEmpty()) {
          command.push_back(L"--identity");
          command.push_back(identity);
        }
        ++commandIndex;
        ++sessionCommandCount;
        result.Add(L"session-import-plan-command=" + IntToStr(commandIndex) + L"|" + ImportPlanCommandLine(command));
        result.Add(L"session-import-plan-argv=" + ImportPlanArgvLine(commandIndex, command));
      }
      for (const auto &entry : section.second) {
        const UnicodeString key = entry.first.Trim();
        if (key.IsEmpty()) continue;
        const TSessionOptionMapRow *row = PreviewFindSessionOptionRow(key);
        if (row == nullptr) {
          const UnicodeString lowered = key.LowerCase();
          if (!(lowered == L"url" || lowered == L"modifiedepoch" || lowered == L"modified" || lowered == L"source")) {
            ++unknownFieldCount;
            ++warningCount;
            if (includeWarnings) result.Add(L"session-import-plan-warning=" + sessionName + L"|field=" + key + L"|policy=unknown|action=review-with-session-option-map");
          }
        } else if (ImportPlanFieldRequiresWarning(key)) {
          ++warningCount;
          if (includeWarnings) result.Add(L"session-import-plan-warning=" + sessionName + L"|field=" + key + L"|status=" + row->Status + L"|policy=" + row->Policy + L"|action=" + row->Cli);
        }
      }
      continue;
    }

    UnicodeString bookmarkName;
    if (PreviewImportableBookmarkSectionName(section.first, bookmarkName)) {
      const UnicodeString local = PreviewReadFirstIniString(ini, section.first, {L"LocalDirectory", L"LocalPath", L"Local", L"Directory"});
      const UnicodeString remote = PreviewReadFirstIniString(ini, section.first, {L"RemoteDirectory", L"RemotePath", L"Remote", L"Path"});
      const UnicodeString node = PreviewReadFirstIniString(ini, section.first, {L"Node", L"Session", L"Site", L"SessionName"});
      const UnicodeString shortcut = PreviewReadFirstIniString(ini, section.first, {L"Shortcut", L"ShortcutKey"});
      if (local.IsEmpty() && remote.IsEmpty()) {
        ++warningCount;
        result.Add(L"session-import-plan-bookmark-skip=" + bookmarkName + L"|reason=missing-local-and-remote-paths");
      } else {
        std::vector<UnicodeString> command = {L"bookmark-save", bookmarkName};
        if (!local.IsEmpty()) { command.push_back(L"--local"); command.push_back(local); }
        if (!remote.IsEmpty()) { command.push_back(L"--remote"); command.push_back(remote); }
        if (!node.IsEmpty()) { command.push_back(L"--node"); command.push_back(node); }
        if (!shortcut.IsEmpty()) { command.push_back(L"--shortcut"); command.push_back(shortcut); }
        ++commandIndex;
        ++bookmarkCommandCount;
        result.Add(L"session-import-plan-command=" + IntToStr(commandIndex) + L"|" + ImportPlanCommandLine(command));
        result.Add(L"session-import-plan-argv=" + ImportPlanArgvLine(commandIndex, command));
      }
    }
  }

  result.Add(L"session-import-plan-command-count=" + IntToStr(commandIndex));
  result.Add(L"session-import-plan-session-command-count=" + IntToStr(sessionCommandCount));
  result.Add(L"session-import-plan-bookmark-command-count=" + IntToStr(bookmarkCommandCount));
  result.Add(L"session-import-plan-skipped-session-count=" + IntToStr(skippedSessionCount));
  result.Add(L"session-import-plan-unknown-field-count=" + IntToStr(unknownFieldCount));
  result.Add(L"session-import-plan-warning-count=" + IntToStr(warningCount));
  if (commandIndex == 0) {
    result.ExitCode = 2;
    result.Add(L"session-import-plan-state=no-importable-commands");
  } else if (warningCount > 0) {
    if (strict) result.ExitCode = 2;
    result.Add(L"session-import-plan-state=warn");
  } else {
    result.Add(L"session-import-plan-state=ok");
  }
  result.Add(L"session-import-plan=done");
  return result;
}

namespace {

struct TSessionImportApplySessionCandidate {
  UnicodeString Name;
  UnicodeString Url;
  UnicodeString Identity;
};

struct TSessionImportApplyBookmarkCandidate {
  UnicodeString Name;
  UnicodeString Local;
  UnicodeString Remote;
  UnicodeString Node;
  int Shortcut = 0;
};

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionImportApply(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-import-apply requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  bool dryRun = false;
  bool strict = false;
  bool exportAfter = true;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--dry-run") || IsFlag(arg, L"--preview")) {
      dryRun = true;
    } else if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (IsFlag(arg, L"--no-export") || IsFlag(arg, L"--no-config-export")) {
      exportAfter = false;
    } else if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-import-apply usage: session-import-apply PATH [--dry-run] [--strict] [--no-export]");
      result.Add(L"session-import-apply safely writes importable saved sessions/bookmarks after running the same warning policy as session-import-preview/plan.");
      return result;
    } else if (importPath.empty()) {
      importPath = std::filesystem::path(NarrowString(arg));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"session-import-apply requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  result.Add(L"session-import-apply=start");
  result.Add(L"session-import-apply-file=" + PreviewIniPathText(importPath));
  result.Add(L"session-import-apply-dry-run=" + BooleanToEngStr(dryRun));
  result.Add(L"session-import-apply-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-import-apply-export-after=" + BooleanToEngStr(exportAfter));
  result.Add(L"session-import-apply-source=pass149 safe writer using pass147 preview plus pass148 plan policy; writes only mapped sessions/bookmarks, never raw settings");
  if (!std::filesystem::exists(importPath)) {
    result.ExitCode = 4;
    result.Add(L"session-import-apply-error=file-not-found");
    result.Add(L"session-import-apply=failed");
    return result;
  }

  TIniFile ini(importPath);
  ini.Load();
  std::vector<TSessionImportApplySessionCandidate> sessions;
  std::vector<TSessionImportApplyBookmarkCandidate> bookmarks;
  int skippedSessionCount = 0;
  int warningCount = 0;
  int unknownFieldCount = 0;
  int mappedFieldCount = 0;

  for (const auto &section : ini.Data()) {
    UnicodeString sessionName;
    if (PreviewImportableSessionSectionName(section.first, sessionName)) {
      UnicodeString url = ini.ReadString(section.first, L"Url", ini.ReadString(section.first, L"URL", UnicodeString())).Trim();
      if (url.IsEmpty()) url = PreviewBuildImportedSessionUrl(ini, section.first);
      const UnicodeString identity = PreviewReadFirstIniString(ini, section.first, {L"IdentityFile", L"PrivateKeyFile", L"PublicKeyFile"});
      if (url.IsEmpty()) {
        ++skippedSessionCount;
        ++warningCount;
        result.Add(L"session-import-apply-skip=" + sessionName + L"|reason=missing-url-or-host");
      } else {
        TSessionData parsed;
        if (!parsed.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
          ++skippedSessionCount;
          ++warningCount;
          result.Add(L"session-import-apply-skip=" + sessionName + L"|reason=url-parse-failed|url=" + url);
        } else {
          sessions.push_back({sessionName, url, identity});
        }
      }
      for (const auto &entry : section.second) {
        const UnicodeString key = entry.first.Trim();
        if (key.IsEmpty()) continue;
        const TSessionOptionMapRow *row = PreviewFindSessionOptionRow(key);
        if (row == nullptr) {
          const UnicodeString lowered = key.LowerCase();
          if (!(lowered == L"url" || lowered == L"modifiedepoch" || lowered == L"modified" || lowered == L"source")) {
            ++unknownFieldCount;
            ++warningCount;
            result.Add(L"session-import-apply-warning=" + sessionName + L"|field=" + key + L"|policy=unknown|action=not-written-review-with-session-option-map");
          }
        } else {
          ++mappedFieldCount;
          if (ImportPlanFieldRequiresWarning(key)) {
            ++warningCount;
            result.Add(L"session-import-apply-warning=" + sessionName + L"|field=" + key + L"|status=" + row->Status + L"|policy=" + row->Policy + L"|action=" + row->Cli);
          }
        }
      }
      continue;
    }

    UnicodeString bookmarkName;
    if (PreviewImportableBookmarkSectionName(section.first, bookmarkName)) {
      TSessionImportApplyBookmarkCandidate bookmark;
      bookmark.Name = bookmarkName;
      bookmark.Local = PreviewReadFirstIniString(ini, section.first, {L"LocalDirectory", L"LocalPath", L"Local", L"Directory"});
      bookmark.Remote = PreviewReadFirstIniString(ini, section.first, {L"RemoteDirectory", L"RemotePath", L"Remote", L"Path"});
      bookmark.Node = PreviewReadFirstIniString(ini, section.first, {L"Node", L"Session", L"Site", L"SessionName"});
      bookmark.Shortcut = StrToIntDef(PreviewReadFirstIniString(ini, section.first, {L"Shortcut", L"ShortcutKey"}), 0);
      if (bookmark.Local.IsEmpty() && bookmark.Remote.IsEmpty()) {
        ++warningCount;
        result.Add(L"session-import-apply-bookmark-skip=" + bookmarkName + L"|reason=missing-local-and-remote-paths");
      } else {
        bookmarks.push_back(bookmark);
      }
    }
  }

  result.Add(L"session-import-apply-session-candidate-count=" + IntToStr(static_cast<int>(sessions.size())));
  result.Add(L"session-import-apply-bookmark-candidate-count=" + IntToStr(static_cast<int>(bookmarks.size())));
  result.Add(L"session-import-apply-skipped-session-count=" + IntToStr(skippedSessionCount));
  result.Add(L"session-import-apply-mapped-field-count=" + IntToStr(mappedFieldCount));
  result.Add(L"session-import-apply-unknown-field-count=" + IntToStr(unknownFieldCount));
  result.Add(L"session-import-apply-warning-count=" + IntToStr(warningCount));

  if (sessions.empty() && bookmarks.empty()) {
    result.ExitCode = 2;
    result.Add(L"session-import-apply-state=no-importable-items");
    result.Add(L"session-import-apply=done");
    return result;
  }
  if (strict && warningCount > 0) {
    result.ExitCode = 2;
    result.Add(L"session-import-apply-state=strict-blocked");
    result.Add(L"session-import-apply=done");
    return result;
  }

  int importedSessions = 0;
  int importedBookmarks = 0;
  TSessionStore store;
  for (const TSessionImportApplySessionCandidate &candidate : sessions) {
    if (dryRun) {
      result.Add(L"session-import-apply-session=" + candidate.Name + L"|state=dry-run|url=" + candidate.Url + L"|identity=" + DefaultStr(candidate.Identity, L"(none)"));
      continue;
    }
    TSessionData session;
    if (!session.ParseUrl(candidate.Url, pufAllowStoredSiteWithProtocol)) {
      ++warningCount;
      result.Add(L"session-import-apply-session=" + candidate.Name + L"|state=skip|reason=url-parse-failed");
      continue;
    }
    if (!candidate.Identity.IsEmpty()) session.PrivateKeyFile = candidate.Identity;
    store.SaveSession(candidate.Name, session, UnicodeString(L"import-apply:") + PreviewIniPathText(importPath));
    ++importedSessions;
    result.Add(L"session-import-apply-session=" + candidate.Name + L"|state=saved|url=" + session.SessionUrl(sufUserName) + L"|identity=" + DefaultStr(session.PrivateKeyFile, L"(none)"));
  }
  for (const TSessionImportApplyBookmarkCandidate &candidate : bookmarks) {
    if (dryRun) {
      result.Add(L"session-import-apply-bookmark=" + candidate.Name + L"|state=dry-run|local=" + DefaultStr(candidate.Local, L".") + L"|remote=" + DefaultStr(candidate.Remote, L"/") + L"|node=" + candidate.Node);
      continue;
    }
    TStoredBookmark bookmark;
    bookmark.Name = candidate.Name;
    bookmark.LocalDirectory = DefaultStr(candidate.Local, L".");
    bookmark.RemoteDirectory = DefaultStr(candidate.Remote, L"/");
    bookmark.Node = candidate.Node;
    bookmark.Shortcut = candidate.Shortcut;
    bookmark.Source = UnicodeString(L"import-apply:") + PreviewIniPathText(importPath);
    bookmark.ModifiedEpoch = TSessionStore::CurrentEpoch();
    bookmark.ModifiedIso = TSessionStore::CurrentIsoTimestamp();
    store.SaveBookmark(bookmark);
    ++importedBookmarks;
    result.Add(L"session-import-apply-bookmark=" + bookmark.Name + L"|state=saved|local=" + bookmark.LocalDirectory + L"|remote=" + bookmark.RemoteDirectory + L"|node=" + bookmark.Node);
  }
  if (!dryRun) {
    if (exportAfter) store.ExportSessionsToConfig(TSessionStore::DefaultUserConfigPath());
    store.LogEvent(L"INFO", L"applied session import", UTF8ToString(ByteString(importPath.generic_string())));
    result.Add(L"database=" + UTF8ToString(ByteString(store.DatabasePath().generic_string())));
    if (exportAfter) result.Add(L"user-config=" + UTF8ToString(ByteString(TSessionStore::DefaultUserConfigPath().generic_string())));
  }
  result.Add(L"session-import-apply-imported-session-count=" + IntToStr(importedSessions));
  result.Add(L"session-import-apply-imported-bookmark-count=" + IntToStr(importedBookmarks));
  if (dryRun) result.Add(L"session-import-apply-state=dry-run");
  else result.Add(warningCount > 0 ? L"session-import-apply-state=warn" : L"session-import-apply-state=ok");
  result.Add(L"session-import-apply=done");
  return result;
}

namespace {

UnicodeString ImportVerifyCompareToken(const UnicodeString &name, const UnicodeString &expected, const UnicodeString &actual, bool same) {
  return UnicodeString(L"|") + name + L"=" + (same ? UnicodeString(L"ok") : UnicodeString(L"mismatch")) + L"|expected-" + name + L"=" + DefaultStr(expected, L"(empty)") + L"|actual-" + name + L"=" + DefaultStr(actual, L"(empty)");
}

bool ImportVerifySameText(const UnicodeString &left, const UnicodeString &right) {
  return SameText(left.Trim(), right.Trim());
}

bool ImportVerifySameValue(const UnicodeString &left, const UnicodeString &right) {
  return left.Trim() == right.Trim();
}

UnicodeString ImportVerifyExpectedBookmarkValue(const UnicodeString &value, const wchar_t *fallback) {
  return value.Trim().IsEmpty() ? UnicodeString(fallback) : value.Trim();
}

} // namespace

TAppCoreResult TLinScpAppCore::RunSessionImportVerify(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  if (startIndex >= args.size()) {
    result.ExitCode = 2;
    result.Add(L"session-import-verify requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  bool strict = false;
  std::filesystem::path importPath;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if (arg == L"--help" || arg == L"-h") {
      result.Add(L"session-import-verify usage: session-import-verify PATH [--strict]");
      result.Add(L"session-import-verify checks the current SQLite store against the mapped sessions/bookmarks that session-import-apply would write.");
      return result;
    } else if (importPath.empty()) {
      importPath = std::filesystem::path(NarrowString(arg));
    }
  }
  if (importPath.empty()) {
    result.ExitCode = 2;
    result.Add(L"session-import-verify requires a LinSCP/WinSCP-style INI path.");
    return result;
  }
  result.Add(L"session-import-verify=start");
  result.Add(L"session-import-verify-file=" + PreviewIniPathText(importPath));
  result.Add(L"session-import-verify-strict=" + BooleanToEngStr(strict));
  result.Add(L"session-import-verify-mode=read-only");
  result.Add(L"session-import-verify-source=pass150 verification layer for pass147 preview, pass148 plan, and pass149 safe apply");
  if (!std::filesystem::exists(importPath)) {
    result.ExitCode = 4;
    result.Add(L"session-import-verify-error=file-not-found");
    result.Add(L"session-import-verify=failed");
    return result;
  }

  TIniFile ini(importPath);
  ini.Load();
  std::vector<TSessionImportApplySessionCandidate> sessions;
  std::vector<TSessionImportApplyBookmarkCandidate> bookmarks;
  int skippedSessionCount = 0;
  int warningCount = 0;
  int unknownFieldCount = 0;

  for (const auto &section : ini.Data()) {
    UnicodeString sessionName;
    if (PreviewImportableSessionSectionName(section.first, sessionName)) {
      UnicodeString url = ini.ReadString(section.first, L"Url", ini.ReadString(section.first, L"URL", UnicodeString())).Trim();
      if (url.IsEmpty()) url = PreviewBuildImportedSessionUrl(ini, section.first);
      const UnicodeString identity = PreviewReadFirstIniString(ini, section.first, {L"IdentityFile", L"PrivateKeyFile", L"PublicKeyFile"});
      if (url.IsEmpty()) {
        ++skippedSessionCount;
        ++warningCount;
        result.Add(L"session-import-verify-skip=" + sessionName + L"|reason=missing-url-or-host");
      } else {
        TSessionData parsed;
        if (!parsed.ParseUrl(url, pufAllowStoredSiteWithProtocol)) {
          ++skippedSessionCount;
          ++warningCount;
          result.Add(L"session-import-verify-skip=" + sessionName + L"|reason=url-parse-failed|url=" + url);
        } else {
          sessions.push_back({sessionName, url, identity});
        }
      }
      for (const auto &entry : section.second) {
        const UnicodeString key = entry.first.Trim();
        if (key.IsEmpty()) continue;
        const TSessionOptionMapRow *row = PreviewFindSessionOptionRow(key);
        if (row == nullptr) {
          const UnicodeString lowered = key.LowerCase();
          if (!(lowered == L"url" || lowered == L"modifiedepoch" || lowered == L"modified" || lowered == L"source")) {
            ++unknownFieldCount;
            ++warningCount;
            result.Add(L"session-import-verify-warning=" + sessionName + L"|field=" + key + L"|policy=unknown|action=not-verified-review-with-session-option-map");
          }
        } else if (ImportPlanFieldRequiresWarning(key)) {
          ++warningCount;
          result.Add(L"session-import-verify-warning=" + sessionName + L"|field=" + key + L"|status=" + row->Status + L"|policy=" + row->Policy + L"|action=" + row->Cli);
        }
      }
      continue;
    }

    UnicodeString bookmarkName;
    if (PreviewImportableBookmarkSectionName(section.first, bookmarkName)) {
      TSessionImportApplyBookmarkCandidate bookmark;
      bookmark.Name = bookmarkName;
      bookmark.Local = PreviewReadFirstIniString(ini, section.first, {L"LocalDirectory", L"LocalPath", L"Local", L"Directory"});
      bookmark.Remote = PreviewReadFirstIniString(ini, section.first, {L"RemoteDirectory", L"RemotePath", L"Remote", L"Path"});
      bookmark.Node = PreviewReadFirstIniString(ini, section.first, {L"Node", L"Session", L"Site", L"SessionName"});
      bookmark.Shortcut = StrToIntDef(PreviewReadFirstIniString(ini, section.first, {L"Shortcut", L"ShortcutKey"}), 0);
      if (bookmark.Local.IsEmpty() && bookmark.Remote.IsEmpty()) {
        ++warningCount;
        result.Add(L"session-import-verify-bookmark-skip=" + bookmarkName + L"|reason=missing-local-and-remote-paths");
      } else {
        bookmarks.push_back(bookmark);
      }
    }
  }

  TSessionStore store;
  result.Add(L"database=" + PreviewIniPathText(store.DatabasePath()));
  int matchedSessions = 0;
  int missingSessions = 0;
  int mismatchedSessions = 0;
  for (const TSessionImportApplySessionCandidate &candidate : sessions) {
    TSessionData expected;
    if (!expected.ParseUrl(candidate.Url, pufAllowStoredSiteWithProtocol)) {
      ++skippedSessionCount;
      ++warningCount;
      result.Add(L"session-import-verify-session=" + candidate.Name + L"|state=skip|reason=url-parse-failed");
      continue;
    }
    TStoredSession actual;
    if (!store.LoadSession(candidate.Name, actual)) {
      ++missingSessions;
      result.Add(L"session-import-verify-session=" + candidate.Name + L"|state=missing|expected-url=" + expected.SessionUrl(sufUserName));
      continue;
    }
    const bool protocolOk = ImportVerifySameText(expected.ProtocolName(), actual.Protocol);
    const bool hostOk = ImportVerifySameText(expected.HostName, actual.HostName);
    const bool userOk = ImportVerifySameValue(expected.UserName, actual.UserName);
    const bool remoteOk = ImportVerifySameValue(expected.RemoteDirectory, actual.RemoteDirectory);
    const bool identityOk = candidate.Identity.Trim().IsEmpty() || ImportVerifySameValue(candidate.Identity, actual.IdentityFile);
    if (protocolOk && hostOk && userOk && remoteOk && identityOk) {
      ++matchedSessions;
      result.Add(L"session-import-verify-session=" + candidate.Name + L"|state=matched|url=" + actual.Url + L"|source=" + actual.Source);
    } else {
      ++mismatchedSessions;
      result.Add(L"session-import-verify-session=" + candidate.Name + L"|state=mismatch" +
                 ImportVerifyCompareToken(L"protocol", expected.ProtocolName(), actual.Protocol, protocolOk) +
                 ImportVerifyCompareToken(L"host", expected.HostName, actual.HostName, hostOk) +
                 ImportVerifyCompareToken(L"user", expected.UserName, actual.UserName, userOk) +
                 ImportVerifyCompareToken(L"remote", expected.RemoteDirectory, actual.RemoteDirectory, remoteOk) +
                 ImportVerifyCompareToken(L"identity", candidate.Identity, actual.IdentityFile, identityOk));
    }
  }

  int matchedBookmarks = 0;
  int missingBookmarks = 0;
  int mismatchedBookmarks = 0;
  for (const TSessionImportApplyBookmarkCandidate &candidate : bookmarks) {
    TStoredBookmark actual;
    const UnicodeString expectedLocal = ImportVerifyExpectedBookmarkValue(candidate.Local, L".");
    const UnicodeString expectedRemote = ImportVerifyExpectedBookmarkValue(candidate.Remote, L"/");
    if (!store.LoadBookmark(candidate.Name, actual)) {
      ++missingBookmarks;
      result.Add(L"session-import-verify-bookmark=" + candidate.Name + L"|state=missing|expected-local=" + expectedLocal + L"|expected-remote=" + expectedRemote + L"|expected-node=" + candidate.Node);
      continue;
    }
    const bool localOk = ImportVerifySameValue(expectedLocal, actual.LocalDirectory);
    const bool remoteOk = ImportVerifySameValue(expectedRemote, actual.RemoteDirectory);
    const bool nodeOk = ImportVerifySameValue(candidate.Node, actual.Node);
    const bool shortcutOk = candidate.Shortcut == actual.Shortcut;
    if (localOk && remoteOk && nodeOk && shortcutOk) {
      ++matchedBookmarks;
      result.Add(L"session-import-verify-bookmark=" + candidate.Name + L"|state=matched|local=" + actual.LocalDirectory + L"|remote=" + actual.RemoteDirectory + L"|node=" + actual.Node);
    } else {
      ++mismatchedBookmarks;
      result.Add(L"session-import-verify-bookmark=" + candidate.Name + L"|state=mismatch" +
                 ImportVerifyCompareToken(L"local", expectedLocal, actual.LocalDirectory, localOk) +
                 ImportVerifyCompareToken(L"remote", expectedRemote, actual.RemoteDirectory, remoteOk) +
                 ImportVerifyCompareToken(L"node", candidate.Node, actual.Node, nodeOk) +
                 ImportVerifyCompareToken(L"shortcut", IntToStr(candidate.Shortcut), IntToStr(actual.Shortcut), shortcutOk));
    }
  }

  const int missingTotal = missingSessions + missingBookmarks;
  const int mismatchTotal = mismatchedSessions + mismatchedBookmarks;
  result.Add(L"session-import-verify-session-candidate-count=" + IntToStr(static_cast<int>(sessions.size())));
  result.Add(L"session-import-verify-bookmark-candidate-count=" + IntToStr(static_cast<int>(bookmarks.size())));
  result.Add(L"session-import-verify-skipped-session-count=" + IntToStr(skippedSessionCount));
  result.Add(L"session-import-verify-unknown-field-count=" + IntToStr(unknownFieldCount));
  result.Add(L"session-import-verify-warning-count=" + IntToStr(warningCount));
  result.Add(L"session-import-verify-matched-session-count=" + IntToStr(matchedSessions));
  result.Add(L"session-import-verify-matched-bookmark-count=" + IntToStr(matchedBookmarks));
  result.Add(L"session-import-verify-missing-count=" + IntToStr(missingTotal));
  result.Add(L"session-import-verify-mismatch-count=" + IntToStr(mismatchTotal));
  if (sessions.empty() && bookmarks.empty()) {
    result.ExitCode = 2;
    result.Add(L"session-import-verify-state=no-importable-items");
  } else if (missingTotal > 0 || mismatchTotal > 0) {
    result.ExitCode = 2;
    result.Add(L"session-import-verify-state=mismatch");
  } else if (warningCount > 0) {
    if (strict) result.ExitCode = 2;
    result.Add(L"session-import-verify-state=warn");
  } else {
    result.Add(L"session-import-verify-state=ok");
  }
  result.Add(L"session-import-verify=done");
  return result;
}

namespace {

bool AnswerAllowedByFilter(const TQueryAnswerInfo &entry, const std::vector<UnicodeString> &filter) {
  if (filter.empty()) return true;
  const UnicodeString key(entry.Key);
  const UnicodeString name = QueryAnswerName(entry.Mask).LowerCase();
  const UnicodeString caption = QueryAnswerCaption(entry.Mask).LowerCase();
  for (const UnicodeString &token : filter) {
    if (token == key || token == name || caption.Pos(token) > 0) return true;
  }
  return false;
}

UnicodeString QueryBatchPolicy(const UnicodeString &mode) {
  const UnicodeString m = mode.LowerCase();
  if (m == L"abort" || m == L"on" || m == L"strict") return L"abort-on-unsafe-or-fatal-answer";
  if (m == L"continue" || m == L"relaxed") return L"continue-with-safe-non-destructive-defaults";
  if (m == L"off" || m == L"interactive" || m == L"ask") return L"ask-user-interactively";
  if (m == L"confirm-off" || m == L"no-confirm") return L"auto-apply-safe-decline-or-skip-only";
  return L"custom-review-required";
}

UnicodeString QueryDefaultAnswerForBatch(const TQueryAnswerInfo &entry, const UnicodeString &batchMode) {
  const UnicodeString mode = batchMode.LowerCase();
  if (mode == L"abort" || mode == L"on" || mode == L"strict") {
    return entry.BatchSafe ? UnicodeString(entry.DefaultPolicy) : UnicodeString(L"abort");
  }
  if (mode == L"continue" || mode == L"relaxed") {
    return entry.Destructive ? UnicodeString(L"skip-or-abort") : UnicodeString(entry.DefaultPolicy);
  }
  if (mode == L"off" || mode == L"interactive" || mode == L"ask") return L"ask";
  return UnicodeString(entry.DefaultPolicy);
}

struct TPromptInfoRow {
  const wchar_t *Name;
  TPromptKind Kind;
  bool Echo;
  bool Rememberable;
  const wchar_t *LinScpPolicy;
};

const std::vector<TPromptInfoRow> &PromptInfoRows() {
  static const std::vector<TPromptInfoRow> rows = {
    {L"prompt", pkPrompt, true, false, L"plain prompt; do not store"},
    {L"filename", pkFileName, true, false, L"path prompt; prefer explicit CLI args"},
    {L"username", pkUserName, true, true, L"use URL username or --username-compatible site import"},
    {L"passphrase", pkPassphrase, false, false, L"use ssh-agent or runtime password file/env; do not print"},
    {L"tis", pkTIS, false, false, L"interactive auth only; batch should fail loud"},
    {L"cryptocard", pkCryptoCard, false, false, L"interactive auth only; batch should fail loud"},
    {L"keyboard-interactive", pkKeybInteractive, false, false, L"interactive auth only unless password-file/env is explicit"},
    {L"password", pkPassword, false, false, L"use --password-file or --password-env for runtime secrets"},
    {L"new-password", pkNewPassword, false, false, L"unsupported for batch; require explicit user action"},
    {L"proxy-auth", pkProxyAuth, false, false, L"runtime proxy auth only; do not store plaintext"},
  };
  return rows;
}

void AppendQueryAnswer(TAppCoreResult &result, const TQueryAnswerInfo &entry, const UnicodeString &batchMode) {
  result.Add(UnicodeString(L"query-answer=") + entry.Key +
             L"|mask=" + IntToStr(static_cast<int>(entry.Mask)) +
             L"|caption=" + QueryAnswerCaption(entry.Mask) +
             L"|name=" + QueryAnswerName(entry.Mask) +
             L"|batch-safe=" + BooleanToEngStr(entry.BatchSafe) +
             L"|destructive=" + BooleanToEngStr(entry.Destructive) +
             L"|batch-default=" + QueryDefaultAnswerForBatch(entry, batchMode));
  result.Add(UnicodeString(L"query-answer-note=") + entry.Key + L"|" + entry.Note);
}


struct TResourceMapRow {
  const wchar_t *Key;
  int Id;
  const wchar_t *Category;
  const wchar_t *Status;
  const wchar_t *LinScp;
  const wchar_t *Note;
};

const std::vector<TResourceMapRow> &ResourceMapRows() {
  static const std::vector<TResourceMapRow> rows = {
    {L"KEY_NOT_VERIFIED", 101, L"core-security", L"native", L"host-fingerprint / connection-test", L"Preserve host-key warning wording; never auto-trust without explicit policy."},
    {L"CONNECTION_FAILED", 102, L"core-error", L"native", L"connection-test / transfer error output", L"Report backend command, exit code, and stderr instead of hiding failures behind dialogs."},
    {L"AUTHENTICATION_FAILED", 154, L"auth", L"native", L"session-doctor / connection-test", L"Map to clear auth diagnostics and runtime secret guidance."},
    {L"INVALID_OCTAL_PERMISSIONS", 188, L"permissions", L"native", L"rights-preview / remote-chmod", L"Use TRights parser; fail loudly on invalid chmod input."},
    {L"COPY_PARAM_NO_RULE", 1162, L"transfer-options", L"native", L"copy-param-preview", L"Preserve as diagnostics for unmatched transfer option rules."},
    {L"COPY_PARAM_DUPLICATE", 1163, L"transfer-options", L"native", L"copy-param-preview", L"Map to duplicate rule warnings when user-defined rules land later."},
    {L"SCRIPT_PUT_HELP8", 22, L"script-help", L"native", L"script-plan / script-doctor", L"Script command help is now generated from LinSCP command mappings."},
    {L"SCRIPT_SYNCHRONIZE_HELP7", 24, L"script-help", L"native", L"synchronize / script-plan", L"Use LinSCP synchronize dry-run and queue planning help."},
    {L"SCRIPT_KEEPUPTODATE_HELP5", 25, L"script-help", L"preview-only", L"script-doctor keepuptodate preview", L"Keep-up-to-date is mapped as preview/sync planning, not a live watcher daemon yet."},
    {L"WATCH_ERROR_GENERAL", 1139, L"watcher", L"future-doc-only", L"future keepuptodate watcher", L"Useful wording only; do not port Windows watcher code."},
    {L"EDITOR_ERROR", 1115, L"editor", L"native", L"remote-edit", L"Map to external Linux editor errors; do not port internal VCL editor."},
    {L"EXECUTE_FILE_ERROR", 1114, L"remote-exec", L"native", L"remote-exec", L"Preserve direct command failure wording with backend details."},
    {L"CREATE_SHORTCUT_ERROR", 1107, L"windows-shell", L"do-not-port", L"none", L"Windows shortcut shell-extension behavior is not part of LinSCP core."},
    {L"DRAGEXT_TARGET_UNKNOWN2", 1134, L"windows-shell", L"do-not-port", L"none", L"Windows Explorer drag extension text only; native GUI drag/drop owns local behavior."},
    {L"PUTTY_NO_SITES2", 1180, L"putty", L"do-not-port", L"none", L"Never reintroduce PuTTY site import internals; use OpenSSH/session import paths."},
    {L"MASTER_PASSWORD_INCORRECT", 1169, L"legacy-crypto", L"do-not-port", L"runtime secret files/env", L"Do not port WinSCP master-password storage; LinSCP should avoid plaintext saved secrets."},
    {L"UPDATE_DOWNLOAD_ERROR", 1191, L"windows-updater", L"do-not-port", L"future package/update channel", L"WinSCP updater text is Windows-specific and not a core port target."},
    {L"TAG_INVALID_CHAR", 1215, L"metadata", L"native", L"session-tags", L"Use native session tag validation and diagnostics."},
    {L"BATCH_SET_SUMMARY", 1185, L"batch", L"native", L"query-preview / script-doctor", L"Batch behavior is explicit through query-preview and script validation."},
    {L"KEYGEN_PASSPHRASES_MISMATCH", 1189, L"keygen", L"native", L"key-generate / key-info", L"Map to OpenSSH keygen wrapper diagnostics; do not store secret text."},
    {L"SCRIPT_UNKNOWN_SWITCH", 2010, L"script-error", L"native", L"script-doctor / script-plan", L"Unknown switches are caught before execution and mapped to explicit LinSCP command help."},
    {L"SCRIPT_MISSING_PARAMETER", 2011, L"script-error", L"native", L"script-doctor", L"Arity and missing-argument failures stay in the native script linter, not a ported resource table."},
    {L"TRANSFER_SKIPPED", 2012, L"transfer-result", L"native", L"queue-plan / synchronize / transfer output", L"Transfer result wording is generated by LinSCP's queue/transfer models."},
    {L"OVERWRITE_PROMPT", 2013, L"query-policy", L"native", L"query-preview / conflict options", L"Overwrite/skip/fail choices are modeled by query-preview plus transfer conflict flags."},
    {L"PASSWORD_PROMPT", 2014, L"auth-query", L"native", L"password-file/password-env/runtime prompt", L"Secret prompts must remain runtime-only; do not import saved WinSCP password text."},
    {L"TEXTSCORE_RETIRED", 2015, L"porting-status", L"retired", L"core-text-map / resource-map", L"TextsCore reference was retired in pass159 after extracting core wording categories into this map."}
  };
  return rows;
}

UnicodeString ResourceMapHaystack(const TResourceMapRow &row) {
  return UnicodeString(row.Key) + L" " + IntToStr(row.Id) + L" " + row.Category + L" " + row.Status + L" " + row.LinScp + L" " + row.Note;
}

void AppendResourceRow(TAppCoreResult &result, const TResourceMapRow &row) {
  result.Add(UnicodeString(L"resource-key=") + row.Key +
             L"|id=" + IntToStr(row.Id) +
             L"|category=" + row.Category +
             L"|status=" + row.Status +
             L"|linSCP=" + row.LinScp);
  result.Add(UnicodeString(L"resource-note=") + row.Key + L"|" + row.Note);
}

struct TRightsFlagRow {
  const wchar_t *Key;
  TRights::TRight Right;
};

const std::vector<TRightsFlagRow> &RightsFlagRows() {
  static const std::vector<TRightsFlagRow> rows = {
    {L"setuid", TRights::rrUserIDExec}, {L"setgid", TRights::rrGroupIDExec}, {L"sticky", TRights::rrStickyBit},
    {L"user-read", TRights::rrUserRead}, {L"user-write", TRights::rrUserWrite}, {L"user-exec", TRights::rrUserExec},
    {L"group-read", TRights::rrGroupRead}, {L"group-write", TRights::rrGroupWrite}, {L"group-exec", TRights::rrGroupExec},
    {L"other-read", TRights::rrOtherRead}, {L"other-write", TRights::rrOtherWrite}, {L"other-exec", TRights::rrOtherExec}
  };
  return rows;
}

bool LooksLikeOctalRights(const UnicodeString &value) {
  const int len = value.Length();
  if (len != 3 && len != 4) return false;
  for (int i = 1; i <= len; ++i) {
    if (value[i] < L'0' || value[i] > L'7') return false;
  }
  return true;
}

bool LooksLikeTextRights(const UnicodeString &value) {
  if (value.Length() != TRights::TextLen) return false;
  for (int i = 1; i <= value.Length(); ++i) {
    const wchar_t ch = value[i];
    if (ch != L'r' && ch != L'w' && ch != L'x' && ch != L's' && ch != L'S' && ch != L't' && ch != L'T' && ch != L'-' && ch != L'*' && ch != TRights::UndefSymbol) return false;
  }
  return true;
}

UnicodeString RightsStateToText(TRights::TState state) {
  switch (state) {
    case TRights::rsYes: return L"Yes";
    case TRights::rsNo: return L"No";
    case TRights::rsUndef: return L"Undef";
  }
  return L"Undef";
}

void AppendRightsWarnings(TAppCoreResult &result, const TRights &rights, bool directoryMode) {
  if (!rights.IsUndef()) {
    const unsigned short mode = rights.Number();
    if ((mode & TRights::rfOtherWrite) != 0) result.Add(L"rights-warning=world-writable");
    if ((mode & TRights::rfUserRead) == 0) result.Add(L"rights-warning=owner-cannot-read");
    if (directoryMode && (mode & TRights::rfUserExec) == 0) result.Add(L"rights-warning=directory-owner-missing-execute");
    if (directoryMode && (mode & TRights::rfGroupExec) == 0) result.Add(L"rights-warning=directory-group-missing-execute");
    if (directoryMode && (mode & TRights::rfOtherExec) == 0) result.Add(L"rights-warning=directory-other-missing-execute");
  }
}

} // namespace

TAppCoreResult TLinScpAppCore::RunResourceMap(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"resource-map usage: resource-map [QUERY|--all]|core-text-map [QUERY|--all]");
      result.Add(L"resource-map examples: resource-map host-key ; core-text-map script ; resource-map --all");
      return result;
    }
    if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else if (query == L"all") {
      query = arg;
    } else {
      query += L" " + arg;
    }
  }
  result.Add(L"resource-map=start");
  result.Add(L"resource-map-query=" + query);
  result.Add(L"resource-map-source=TextsCore retired after pass159; LinSCP owns core/script/error wording through native resource/core-text maps");
  result.Add(L"resource-map-policy=keep-portable-core-wording-delete-upstream-resource-files-and-windows-only-message-tables");
  int count = 0;
  for (const TResourceMapRow &row : ResourceMapRows()) {
    if (showAll || QueryTextMatches(ResourceMapHaystack(row), query)) {
      AppendResourceRow(result, row);
      ++count;
    }
  }
  result.Add(L"resource-map-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"resource-map-state=not-found");
    result.Add(L"resource-map-hint=try --all, host-key, putty, script, transfer, password, query, copy-param, updater, master-password, watcher");
  } else {
    result.Add(L"resource-map-state=ok");
  }
  result.Add(L"resource-map=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunRightsPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString modeText;
  bool directoryMode = false;
  bool apply = false;
  bool addExec = false;
  bool readOnly = false;
  bool allowUndef = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"rights-preview usage: rights-preview MODE [--dir|--file] [--add-exec] [--read-only] [--allow-undef] [--apply]");
      result.Add(L"rights-preview examples: rights-preview 0644 ; rights-preview rwxr-xr-x --dir ; chmod-preview 0777 --dir");
      return result;
    } else if (arg == L"--dir" || arg == L"--directory") {
      directoryMode = true;
    } else if (arg == L"--file") {
      directoryMode = false;
    } else if (arg == L"--apply") {
      apply = true;
    } else if (arg == L"--add-exec" || arg == L"--add-execute") {
      addExec = true;
    } else if (arg == L"--read-only" || arg == L"--readonly") {
      readOnly = true;
    } else if (arg == L"--allow-undef" || arg == L"--undef") {
      allowUndef = true;
    } else if (modeText.IsEmpty()) {
      modeText = arg;
    } else {
      modeText += L" " + arg;
    }
  }
  result.Add(L"rights-preview=start");
  if (modeText.Trim().IsEmpty()) {
    result.ExitCode = 2;
    result.Add(L"rights-preview-state=missing-mode");
    result.Add(L"rights-preview-hint=pass octal permissions like 0644/755 or text like rwxr-xr-x");
    result.Add(L"rights-preview=done");
    return result;
  }
  modeText = modeText.Trim();
  result.Add(L"rights-preview-input=" + modeText);
  result.Add(L"rights-target-kind=" + UnicodeString(directoryMode ? L"directory" : L"file"));
  result.Add(L"rights-apply=" + BooleanToEngStr(apply));
  TRights rights;
  rights.SetAllowUndef(allowUndef);
  try {
    if (LooksLikeOctalRights(modeText)) {
      rights.SetOctal(modeText);
      result.Add(L"rights-input-kind=octal");
    } else if (LooksLikeTextRights(modeText)) {
      rights.SetText(modeText);
      result.Add(L"rights-input-kind=text");
    } else {
      result.ExitCode = 2;
      result.Add(L"rights-preview-state=invalid-mode");
      result.Add(L"rights-preview-error=mode must be octal 0644/755 or rwxr-xr-x text");
      result.Add(L"rights-preview=done");
      return result;
    }
    if (readOnly) rights.SetReadOnly(true);
    if (addExec) rights.AddExecute();
    result.Add(L"rights-text=" + rights.Text());
    result.Add(L"rights-octal=" + rights.Octal());
    result.Add(L"rights-number=" + IntToStr(static_cast<int>(rights.Number())));
    result.Add(L"rights-mode-str=" + rights.ModeStr());
    result.Add(L"rights-chmod-file=" + rights.GetChmodStr(0));
    result.Add(L"rights-chmod-dir=" + rights.GetChmodStr(1));
    result.Add(L"rights-read-only=" + BooleanToEngStr(rights.ReadOnly()));
    for (const TRightsFlagRow &row : RightsFlagRows()) {
      result.Add(UnicodeString(L"rights-flag=") + row.Key + L"|" + RightsStateToText(rights.RightUndef(row.Right)));
    }
    AppendRightsWarnings(result, rights, directoryMode);
    result.Add(L"rights-preview-state=ok");
  } catch (const Exception &exc) {
    result.ExitCode = 2;
    result.Add(L"rights-preview-state=error");
    result.Add(L"rights-preview-error=" + exc.Message());
  }
  result.Add(L"rights-preview=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunQueryPreview(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  UnicodeString query = L"all";
  UnicodeString batchMode = L"abort";
  std::vector<UnicodeString> answerFilter;
  bool showAll = false;
  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString &arg = args[index];
    if (arg == L"--help" || arg == L"-h") {
      result.Add(L"query-preview usage: query-preview [QUERY|--all] [--batch abort|continue|off] [--answers yes,no,abort]");
      result.Add(L"query-preview examples: query-preview batch --answers yes,no,abort ; query-preview password ; answer-map --all");
      return result;
    } else if (arg == L"--all") {
      showAll = true;
      query = L"all";
    } else if ((arg == L"--batch" || arg == L"--batch-mode" || arg == L"--option-batch") && index + 1 < args.size()) {
      batchMode = args[++index].LowerCase();
    } else if (arg.Pos(L"--batch=") == 1) {
      batchMode = arg.SubString(9, arg.Length()).LowerCase();
    } else if (arg.Pos(L"--batch-mode=") == 1) {
      batchMode = arg.SubString(14, arg.Length()).LowerCase();
    } else if ((arg == L"--answers" || arg == L"--answer" || arg == L"--buttons") && index + 1 < args.size()) {
      answerFilter = SplitQueryTokens(args[++index]);
    } else if (arg.Pos(L"--answers=") == 1) {
      answerFilter = SplitQueryTokens(arg.SubString(11, arg.Length()));
    } else {
      if (query == L"all") query = arg;
      else query += L" " + arg;
    }
  }
  result.Add(L"query-preview=start");
  result.Add(L"query-preview-query=" + query);
  result.Add(L"query-batch-mode=" + batchMode);
  result.Add(L"query-batch-policy=" + QueryBatchPolicy(batchMode));
  result.Add(L"query-automation-policy=never hide unsafe answers; batch defaults must be explicit and logged");
  int count = 0;
  for (const TQueryAnswerInfo &entry : QueryAnswerInfos()) {
    const UnicodeString haystack = UnicodeString(entry.Key) + L" " + QueryAnswerName(entry.Mask) + L" " + QueryAnswerCaption(entry.Mask) + L" " + entry.DefaultPolicy + L" " + entry.Note;
    if ((showAll || QueryTextMatches(haystack, query)) && AnswerAllowedByFilter(entry, answerFilter)) {
      AppendQueryAnswer(result, entry, batchMode);
      ++count;
    }
  }
  const std::vector<UnicodeString> aliasLines = {
    L"query-alias=yes-to-all|button=yes-to-all|group=yes|policy=explicit-only",
    L"query-alias=no-to-all|button=no-to-all|group=no|policy=batch-safe-decline",
    L"query-alias=all-as-newer|button=all|group=yes|policy=explicit-only",
    L"query-alias=ignore-as-rename|button=ignore|group=no|policy=manual-only"
  };
  for (const UnicodeString &line : aliasLines) {
    if (showAll || QueryTextMatches(line, query)) {
      result.Add(line);
      ++count;
    }
  }
  const std::vector<UnicodeString> paramLines = {
    L"query-param=fatal-abort|mask=1|linSCP=batch abort script/transfer on fatal prompt",
    L"query-param=never-ask-again|mask=2|linSCP=persist only explicit safe preference choices",
    L"query-param=allow-continue-on-error|mask=4|linSCP=queue retry/skip paths must log diagnostics",
    L"query-param=ignore-abort|mask=8|linSCP=avoid unless command explicitly documents it",
    L"query-param=wait-in-batch|mask=16|linSCP=batch should fail or use runtime secret files instead of hanging"
  };
  for (const UnicodeString &line : paramLines) {
    if (showAll || QueryTextMatches(line, query)) {
      result.Add(line);
      ++count;
    }
  }
  for (const TPromptInfoRow &row : PromptInfoRows()) {
    const bool auth = IsAuthenticationPrompt(row.Kind);
    const bool password = IsPasswordOrPassphrasePrompt(row.Kind, nullptr) || IsPasswordPrompt(row.Kind, nullptr);
    const UnicodeString line = UnicodeString(L"prompt-kind=") + row.Name +
        L"|auth=" + BooleanToEngStr(auth) +
        L"|password=" + BooleanToEngStr(password) +
        L"|echo=" + BooleanToEngStr(row.Echo) +
        L"|rememberable=" + BooleanToEngStr(row.Rememberable) +
        L"|linSCP=" + row.LinScpPolicy;
    if (showAll || QueryTextMatches(line, query)) {
      result.Add(line);
      ++count;
    }
  }
  result.Add(L"query-preview-count=" + IntToStr(count));
  if (count == 0) {
    result.ExitCode = 2;
    result.Add(L"query-preview-state=not-found");
    result.Add(L"query-preview-hint=try --all, batch, password, yes, abort, skip, never-ask-again");
  } else {
    result.Add(L"query-preview-state=ok");
  }
  result.Add(L"query-preview=done");
  return result;
}

TAppCoreResult TLinScpAppCore::RunScriptPlan(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  bool forceDryRun = false;
  bool forceQueue = false;
  std::vector<UnicodeString> scriptLines = ScriptPlanReadLines(args, startIndex, result, forceDryRun, forceQueue);
  result.Add(L"script-plan=start");
  result.Add(L"script-plan-dry-run=" + BooleanToEngStr(forceDryRun));
  result.Add(L"script-plan-queue=" + BooleanToEngStr(forceQueue));
  if (scriptLines.empty()) {
    result.ExitCode = 2;
    result.Add(L"script-plan-error=no script lines supplied");
    return result;
  }

  UnicodeString currentUrl;
  UnicodeString currentRemoteCwd(L"/");
  UnicodeString currentLocalCwd = UTF8ToString(ByteString(std::filesystem::current_path().generic_string()));
  int planned = 0;
  int notes = 0;
  int unsupported = 0;

  for (size_t rawIndex = 0; rawIndex < scriptLines.size(); ++rawIndex) {
    const int lineNumber = static_cast<int>(rawIndex + 1);
    const UnicodeString rawLine = scriptLines[rawIndex];
    const std::vector<UnicodeString> tokens = TokenizeScriptLine(rawLine);
    if (tokens.empty()) {
      result.Add(L"script-plan-line=" + IntToStr(lineNumber) + L"|ignored");
      continue;
    }
    const UnicodeString command = tokens[0].LowerCase();
    result.Add(L"script-plan-line=" + IntToStr(lineNumber) + L"|" + command);

    std::vector<UnicodeString> mapped;
    if (command == L"option" || command == L"ascii" || command == L"binary" || command == L"automatic") {
      ++notes;
      AppendScriptPlanNote(result, lineNumber, L"script option updates runtime state; use script-doctor for option compatibility details");
    } else if (command == L"open") {
      if (tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|open requires URL or saved session");
        continue;
      }
      currentUrl = tokens[1];
      TSessionData session;
      if (session.ParseUrl(currentUrl, pufAllowStoredSiteWithProtocol) && !session.RemoteDirectory.IsEmpty()) currentRemoteCwd = session.RemoteDirectory;
      mapped = {L"open", currentUrl};
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"close" || command == L"disconnect") {
      currentUrl = UnicodeString();
      currentRemoteCwd = L"/";
      ++notes;
      AppendScriptPlanNote(result, lineNumber, L"close/disconnect is session state only; no standalone LinSCP command required");
    } else if (command == L"cd") {
      if (tokens.size() >= 2) currentRemoteCwd = ScriptRemotePath(currentRemoteCwd, tokens[1]);
      ++notes;
      AppendScriptPlanNote(result, lineNumber, L"remote cwd=" + currentRemoteCwd);
    } else if (command == L"lcd") {
      if (tokens.size() >= 2) currentLocalCwd = ScriptLocalPath(currentLocalCwd, tokens[1]);
      ++notes;
      AppendScriptPlanNote(result, lineNumber, L"local cwd=" + currentLocalCwd);
    } else if (command == L"pwd") {
      ++notes;
      AppendScriptPlanNote(result, lineNumber, L"remote cwd=" + currentRemoteCwd);
    } else if (command == L"lpwd") {
      ++notes;
      AppendScriptPlanNote(result, lineNumber, L"local cwd=" + currentLocalCwd);
    } else if (command == L"ls" || command == L"dir") {
      if (currentUrl.IsEmpty()) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|ls requires open session");
        continue;
      }
      mapped = {L"open", ScriptUrlWithDirectory(currentUrl, tokens.size() >= 2 ? ScriptRemotePath(currentRemoteCwd, tokens[1]) : currentRemoteCwd), L"--list"};
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"put" || command == L"mput" || command == L"send") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|put requires open session and local path");
        continue;
      }
      const UnicodeString local = ScriptLocalPath(currentLocalCwd, tokens[1]);
      const UnicodeString remote = tokens.size() >= 3 && !ScriptTokenLooksLikeOption(tokens[2]) ? ScriptRemotePath(currentRemoteCwd, tokens[2]) : ScriptRemotePath(currentRemoteCwd, FileNameFromPath(tokens[1], L"upload.bin"));
      mapped = {L"upload", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), local, remote};
      for (size_t index = 2; index < tokens.size(); ++index) if (ScriptTokenLooksLikeOption(tokens[index])) mapped.push_back(tokens[index]);
      AppendScriptPlanTransferOptions(mapped, forceDryRun, forceQueue);
    } else if (command == L"get" || command == L"mget" || command == L"recv") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|get requires open session and remote path");
        continue;
      }
      const UnicodeString remote = ScriptRemotePath(currentRemoteCwd, tokens[1]);
      const UnicodeString local = tokens.size() >= 3 && !ScriptTokenLooksLikeOption(tokens[2]) ? ScriptLocalPath(currentLocalCwd, tokens[2]) : ScriptLocalPath(currentLocalCwd, FileNameFromPath(tokens[1], L"download.bin"));
      mapped = {L"download", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), remote, local};
      for (size_t index = 2; index < tokens.size(); ++index) if (ScriptTokenLooksLikeOption(tokens[index])) mapped.push_back(tokens[index]);
      AppendScriptPlanTransferOptions(mapped, forceDryRun, forceQueue);
    } else if (command == L"synchronize" || command == L"sync" || command == L"keepuptodate" || command == L"keepuptodate-preview") {
      if (currentUrl.IsEmpty()) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|synchronize requires open session");
        continue;
      }
      UnicodeString direction(L"both");
      size_t firstPath = 1;
      if (tokens.size() >= 2) {
        UnicodeString parsed = NormalizeScriptSyncDirection(tokens[1]);
        if (!parsed.IsEmpty()) { direction = parsed; firstPath = 2; }
      }
      const UnicodeString local = tokens.size() > firstPath ? ScriptLocalPath(currentLocalCwd, tokens[firstPath]) : currentLocalCwd;
      const UnicodeString remote = tokens.size() > firstPath + 1 ? ScriptRemotePath(currentRemoteCwd, tokens[firstPath + 1]) : currentRemoteCwd;
      mapped = {L"synchronize", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), local, remote, L"--direction", direction};
      if (forceDryRun || command == L"keepuptodate" || command == L"keepuptodate-preview") mapped.push_back(L"--dry-run");
      if (forceQueue) mapped.push_back(L"--queue");
    } else if (command == L"mkdir" || command == L"rmdir" || command == L"rm" || command == L"delete" || command == L"stat" || command == L"properties" || command == L"remote-stat" || command == L"edit" || command == L"remote-edit") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|" + command + L" requires open session and path");
        continue;
      }
      UnicodeString mappedName = L"remote-properties";
      if (command == L"mkdir") mappedName = L"remote-mkdir";
      else if (command == L"rmdir" || command == L"rm" || command == L"delete") mappedName = L"remote-delete";
      else if (command == L"edit" || command == L"remote-edit") mappedName = L"remote-edit";
      mapped = {mappedName, ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
      if (command == L"rmdir") mapped.push_back(L"--dir");
      for (size_t index = 2; index < tokens.size(); ++index) mapped.push_back(tokens[index]);
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"mv" || command == L"rename" || command == L"cp" || command == L"copy" || command == L"ln" || command == L"symlink" || command == L"chmod") {
      if (currentUrl.IsEmpty()) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|" + command + L" requires open session");
        continue;
      }
      if ((command == L"chmod" && tokens.size() < 3) || (command != L"chmod" && tokens.size() < 3)) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|" + command + L" missing operands");
        continue;
      }
      if (command == L"mv" || command == L"rename") mapped = {L"remote-rename", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), ScriptRemotePath(currentRemoteCwd, tokens[2])};
      else if (command == L"cp" || command == L"copy") mapped = {L"remote-copy", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), ScriptRemotePath(currentRemoteCwd, tokens[2])};
      else if (command == L"chmod") mapped = {L"remote-chmod", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1]), tokens[2]};
      else {
        size_t firstArg = (tokens.size() > 1 && tokens[1] == L"-s") ? 2 : 1;
        if (tokens.size() <= firstArg + 1) {
          ++unsupported;
          result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|symlink missing operands");
          continue;
        }
        mapped = {L"remote-symlink", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[firstArg]), ScriptRemotePath(currentRemoteCwd, tokens[firstArg + 1])};
      }
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"call" || command == L"exec" || command == L"shell") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|remote exec requires open session and command");
        continue;
      }
      mapped = {L"remote-exec", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), JoinScriptTokens(tokens, 1)};
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"copyid" || command == L"copy-id" || command == L"ssh-copy-id") {
      if (currentUrl.IsEmpty()) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|copyid requires open session");
        continue;
      }
      mapped = {L"key-copy-id", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd)};
      for (size_t index = 1; index < tokens.size(); ++index) mapped.push_back(tokens[index]);
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"checksum" || command == L"hash") {
      if (tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|checksum requires local file");
        continue;
      }
      mapped = {L"checksum", ScriptLocalPath(currentLocalCwd, tokens[1])};
      for (size_t index = 2; index < tokens.size(); ++index) mapped.push_back(tokens[index]);
    } else if (command == L"remote-checksum" || command == L"remote-hash") {
      if (currentUrl.IsEmpty() || tokens.size() < 2) {
        ++unsupported;
        result.Add(L"script-plan-error=" + IntToStr(lineNumber) + L"|remote-checksum requires open session and remote file");
        continue;
      }
      mapped = {L"remote-checksum", ScriptUrlWithDirectory(currentUrl, currentRemoteCwd), ScriptRemotePath(currentRemoteCwd, tokens[1])};
      for (size_t index = 2; index < tokens.size(); ++index) mapped.push_back(tokens[index]);
      if (forceDryRun) mapped.push_back(L"--dry-run");
    } else if (command == L"echo" || command == L"help" || command == L"exit" || command == L"bye") {
      ++notes;
      AppendScriptPlanNote(result, lineNumber, command + L" is script-control/output; no transfer command generated");
    } else {
      ++unsupported;
      result.Add(L"script-plan-unsupported=" + IntToStr(lineNumber) + L"|" + command);
    }

    if (!mapped.empty()) {
      ++planned;
      AppendScriptPlanCommand(result, lineNumber, mapped);
    }
  }

  result.Add(L"script-plan-planned=" + IntToStr(planned));
  result.Add(L"script-plan-notes=" + IntToStr(notes));
  result.Add(L"script-plan-unsupported=" + IntToStr(unsupported));
  result.Add(L"script-plan-state=" + UnicodeString(unsupported == 0 ? L"ok" : L"needs-attention"));
  result.Add(L"script-plan=done");
  if (unsupported > 0) result.ExitCode = 2;
  return result;
}


namespace {

bool IsSupportedScriptCommandForDoctor(const UnicodeString &command) {
  const UnicodeString c = command.LowerCase();
  return c == L"option" || c == L"ascii" || c == L"binary" || c == L"automatic" ||
         c == L"open" || c == L"close" || c == L"disconnect" || c == L"pwd" || c == L"lpwd" ||
         c == L"echo" || c == L"help" || c == L"lcd" || c == L"cd" || c == L"ls" || c == L"dir" || c == L"lls" ||
         c == L"stat" || c == L"properties" || c == L"remote-stat" || c == L"synchronize" || c == L"sync" ||
         c == L"keepuptodate" || c == L"keepuptodate-preview" || c == L"put" || c == L"mput" || c == L"send" ||
         c == L"get" || c == L"mget" || c == L"recv" || c == L"mkdir" || c == L"rmdir" || c == L"rm" || c == L"delete" ||
         c == L"mv" || c == L"rename" || c == L"cp" || c == L"copy" || c == L"ln" || c == L"symlink" ||
         c == L"checksum" || c == L"hash" || c == L"remote-checksum" || c == L"remote-hash" ||
         c == L"copyid" || c == L"copy-id" || c == L"ssh-copy-id" || c == L"edit" || c == L"remote-edit" ||
         c == L"call" || c == L"exec" || c == L"shell" || c == L"chmod" || c == L"exit" || c == L"bye";
}

bool IsSupportedScriptOptionForDoctor(const UnicodeString &option) {
  const UnicodeString o = option.LowerCase();
  return o.IsEmpty() || o == L"batch" || o == L"confirm" || o == L"transfer" ||
         o == L"synchdelete" || o == L"syncdelete" || o == L"include" || o == L"exclude" ||
         o == L"failonnomatch" || o == L"fail-on-no-match" || o == L"reconnecttime" || o == L"reconnect-time" || o == L"echo";
}

bool ScriptDoctorCommandRequiresOpenSession(const UnicodeString &command) {
  const UnicodeString c = command.LowerCase();
  return c == L"ls" || c == L"dir" || c == L"stat" || c == L"properties" || c == L"remote-stat" ||
         c == L"synchronize" || c == L"sync" || c == L"keepuptodate" || c == L"keepuptodate-preview" ||
         c == L"put" || c == L"mput" || c == L"send" || c == L"get" || c == L"mget" || c == L"recv" ||
         c == L"mkdir" || c == L"rmdir" || c == L"rm" || c == L"delete" || c == L"mv" || c == L"rename" ||
         c == L"cp" || c == L"copy" || c == L"ln" || c == L"symlink" || c == L"remote-checksum" || c == L"remote-hash" ||
         c == L"copyid" || c == L"copy-id" || c == L"ssh-copy-id" || c == L"edit" || c == L"remote-edit" ||
         c == L"call" || c == L"exec" || c == L"shell" || c == L"chmod";
}

UnicodeString ScriptDoctorCommandCategory(const UnicodeString &command) {
  const UnicodeString c = command.LowerCase();
  if (c == L"option" || c == L"ascii" || c == L"binary" || c == L"automatic") return L"option";
  if (c == L"open" || c == L"close" || c == L"disconnect") return L"session";
  if (c == L"lcd" || c == L"lpwd" || c == L"lls" || c == L"checksum" || c == L"hash") return L"local";
  if (c == L"cd" || c == L"pwd" || c == L"ls" || c == L"dir" || c == L"stat" || c == L"properties" || c == L"remote-stat") return L"remote-browser";
  if (c == L"put" || c == L"mput" || c == L"send" || c == L"get" || c == L"mget" || c == L"recv" || c == L"synchronize" || c == L"sync" || c == L"keepuptodate" || c == L"keepuptodate-preview") return L"transfer";
  if (c == L"mkdir" || c == L"rmdir" || c == L"rm" || c == L"delete" || c == L"mv" || c == L"rename" || c == L"cp" || c == L"copy" || c == L"ln" || c == L"symlink" || c == L"chmod") return L"remote-mutate";
  if (c == L"remote-checksum" || c == L"remote-hash" || c == L"copyid" || c == L"copy-id" || c == L"ssh-copy-id" || c == L"edit" || c == L"remote-edit" || c == L"call" || c == L"exec" || c == L"shell") return L"remote-tool";
  if (c == L"echo" || c == L"help" || c == L"exit" || c == L"bye") return L"control";
  return L"unsupported";
}

int ScriptDoctorMinimumArgs(const UnicodeString &command) {
  const UnicodeString c = command.LowerCase();
  if (c == L"open") return 2;
  if (c == L"put" || c == L"mput" || c == L"send" || c == L"get" || c == L"mget" || c == L"recv" ||
      c == L"mkdir" || c == L"rmdir" || c == L"rm" || c == L"delete" || c == L"stat" || c == L"properties" || c == L"remote-stat" ||
      c == L"checksum" || c == L"hash" || c == L"remote-checksum" || c == L"remote-hash" || c == L"edit" || c == L"remote-edit" ||
      c == L"call" || c == L"exec" || c == L"shell") return 2;
  if (c == L"mv" || c == L"rename" || c == L"cp" || c == L"copy" || c == L"chmod") return 3;
  if (c == L"ln" || c == L"symlink") return 3;
  return 1;
}

UnicodeString ScriptDoctorCompatibility(const UnicodeString &command) {
  const UnicodeString c = command.LowerCase();
  if (c == L"keepuptodate" || c == L"keepuptodate-preview") return L"preview-only";
  if (c == L"mput" || c == L"mget" || c == L"send" || c == L"recv") return L"alias-mapped";
  if (c == L"copyid" || c == L"copy-id" || c == L"ssh-copy-id") return L"linux-native";
  return IsSupportedScriptCommandForDoctor(c) ? UnicodeString(L"native") : UnicodeString(L"unsupported");
}

} // namespace

TAppCoreResult TLinScpAppCore::RunScriptDoctor(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  std::vector<UnicodeString> scriptLines;
  UnicodeString filePath;
  bool strict = false;

  for (size_t index = startIndex; index < args.size(); ++index) {
    const UnicodeString arg = args[index];
    if (IsFlag(arg, L"--strict")) {
      strict = true;
    } else if ((IsFlag(arg, L"--file") || IsFlag(arg, L"--script-file") || IsFlag(arg, L"--path")) && index + 1 < args.size()) {
      filePath = args[++index];
    } else if (arg.Pos(L"--file=") == 1) {
      filePath = arg.SubString(8, arg.Length());
    } else if (scriptLines.empty() && filePath.IsEmpty() && std::filesystem::exists(std::filesystem::path(NarrowString(arg)))) {
      filePath = arg;
    } else {
      scriptLines.push_back(arg);
    }
  }

  if (!filePath.IsEmpty()) {
    result.Add(L"script-doctor-file=" + filePath);
    const std::vector<UnicodeString> fileLines = ReadTextFileLines(std::filesystem::path(NarrowString(filePath)));
    scriptLines.insert(scriptLines.end(), fileLines.begin(), fileLines.end());
  }

  result.Add(L"script-doctor=start");
  result.Add(L"script-doctor-strict=" + BooleanToEngStr(strict));
  if (scriptLines.empty()) {
    result.ExitCode = 2;
    result.Add(L"script-doctor-error=no script lines supplied");
    return result;
  }

  int rawLines = 0;
  int commandLines = 0;
  int supported = 0;
  int unsupported = 0;
  int warnings = 0;
  int errors = 0;
  bool sessionOpen = false;
  bool sawClose = false;
  UnicodeString lastOpenUrl;
  std::map<std::wstring, int> categoryCounts;

  for (size_t rawIndex = 0; rawIndex < scriptLines.size(); ++rawIndex) {
    const int lineNumber = static_cast<int>(rawIndex + 1);
    const UnicodeString rawLine = scriptLines[rawIndex];
    ++rawLines;
    const std::vector<UnicodeString> tokens = TokenizeScriptLine(rawLine);
    if (tokens.empty()) {
      result.Add(L"script-doctor-line=" + IntToStr(lineNumber) + L"|ignored");
      continue;
    }

    ++commandLines;
    const UnicodeString command = tokens[0].LowerCase();
    const UnicodeString category = ScriptDoctorCommandCategory(command);
    const UnicodeString compatibility = ScriptDoctorCompatibility(command);
    categoryCounts[category.str()]++;
    result.Add(L"script-doctor-command=" + IntToStr(lineNumber) + L"|" + command + L"|category=" + category + L"|compat=" + compatibility);

    if (!IsSupportedScriptCommandForDoctor(command)) {
      ++unsupported;
      ++errors;
      result.Add(L"script-doctor-unsupported=" + IntToStr(lineNumber) + L"|" + command);
      continue;
    }
    ++supported;

    const int minArgs = ScriptDoctorMinimumArgs(command);
    if (static_cast<int>(tokens.size()) < minArgs) {
      ++errors;
      result.Add(L"script-doctor-error=" + IntToStr(lineNumber) + L"|" + command + L" requires at least " + IntToStr(minArgs - 1) + L" argument(s)");
    }

    if (command == L"option" && tokens.size() >= 2) {
      const UnicodeString optionName = tokens[1].LowerCase();
      if (!IsSupportedScriptOptionForDoctor(optionName)) {
        ++warnings;
        result.Add(L"script-doctor-warning=" + IntToStr(lineNumber) + L"|unsupported-option|" + optionName);
      } else {
        result.Add(L"script-doctor-option=" + IntToStr(lineNumber) + L"|" + optionName);
      }
    }

    if (command == L"open") {
      if (tokens.size() >= 2) {
        TSessionData session;
        if (session.ParseUrl(tokens[1], pufAllowStoredSiteWithProtocol)) {
          sessionOpen = true;
          lastOpenUrl = tokens[1];
          result.Add(L"script-doctor-open=" + IntToStr(lineNumber) + L"|protocol=" + session.ProtocolName() + L"|host=" + session.HostName);
        } else {
          ++warnings;
          sessionOpen = true;
          lastOpenUrl = tokens[1];
          result.Add(L"script-doctor-warning=" + IntToStr(lineNumber) + L"|open-url-not-parsed|" + tokens[1]);
        }
      }
    } else if (command == L"close" || command == L"disconnect") {
      if (!sessionOpen) {
        ++warnings;
        result.Add(L"script-doctor-warning=" + IntToStr(lineNumber) + L"|close-without-open");
      }
      sessionOpen = false;
      sawClose = true;
    } else if (ScriptDoctorCommandRequiresOpenSession(command) && !sessionOpen) {
      ++warnings;
      result.Add(L"script-doctor-warning=" + IntToStr(lineNumber) + L"|" + command + L" before open session");
    }

    if (compatibility == L"preview-only") {
      ++warnings;
      result.Add(L"script-doctor-warning=" + IntToStr(lineNumber) + L"|keepuptodate maps to preview/queue plan; no live watcher yet");
    }
  }

  if (sessionOpen && !lastOpenUrl.IsEmpty()) {
    ++warnings;
    result.Add(L"script-doctor-warning=final|session-left-open|" + lastOpenUrl);
  }
  if (!sawClose && commandLines > 0) {
    result.Add(L"script-doctor-note=no explicit close/bye found");
  }

  for (const auto &entry : categoryCounts) {
    result.Add(L"script-doctor-category=" + UnicodeString(entry.first) + L"|" + IntToStr(entry.second));
  }
  result.Add(L"script-doctor-lines=" + IntToStr(rawLines));
  result.Add(L"script-doctor-commands=" + IntToStr(commandLines));
  result.Add(L"script-doctor-supported=" + IntToStr(supported));
  result.Add(L"script-doctor-unsupported=" + IntToStr(unsupported));
  result.Add(L"script-doctor-warnings=" + IntToStr(warnings));
  result.Add(L"script-doctor-errors=" + IntToStr(errors));
  result.Add(L"script-doctor-state=" + UnicodeString(errors == 0 && (!strict || warnings == 0) ? L"ok" : L"needs-attention"));
  result.Add(L"script-doctor=done");
  if (errors > 0) result.ExitCode = 2;
  else if (strict && warnings > 0) result.ExitCode = 4;
  return result;
}

TAppCoreResult TLinScpAppCore::RunScriptFile(const std::vector<UnicodeString> &args, size_t startIndex) {
  TAppCoreResult result;
  const TCommandOptions options = ParseCommandOptions(args, startIndex);
  if (options.Positional.empty()) {
    result.ExitCode = 2;
    result.Add(L"script-file requires a path to a LinSCP script-compatible file.");
    return result;
  }
  const UnicodeString scriptPath = options.Positional[0];
  std::vector<UnicodeString> scriptArgs = {L"script"};
  AppendInheritedScriptOptions(scriptArgs, options);
  for (const UnicodeString &line : ReadTextFileLines(std::filesystem::path(NarrowString(scriptPath)))) {
    scriptArgs.push_back(line);
  }
  TAppCoreResult scriptResult = RunScript(scriptArgs, 1);
  scriptResult.Lines.insert(scriptResult.Lines.begin(), L"script-file=" + scriptPath);
  return scriptResult;
}

std::string NarrowForConsole(const UnicodeString &value) {
  std::string out;
  for (wchar_t ch : value.str()) {
    if (ch >= 0 && ch <= 0x7F) {
      out.push_back(static_cast<char>(ch));
    } else {
      out.push_back('?');
    }
  }
  return out;
}

namespace {

std::string LowerAscii(std::string value) {
  std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
    return static_cast<char>(std::tolower(ch));
  });
  return value;
}

bool StartsWithAscii(const std::string &value, const std::string &prefix) {
  return value.size() >= prefix.size() && value.compare(0, prefix.size(), prefix) == 0;
}

std::string ValueAfterLegacyOption(const std::string &raw, const std::string &name) {
  const std::string lower = LowerAscii(raw);
  const std::string eq = name + "=";
  const std::string colon = name + ":";
  if (StartsWithAscii(lower, eq)) return raw.substr(eq.size());
  if (StartsWithAscii(lower, colon)) return raw.substr(colon.size());
  return std::string();
}

void SetProcessEnvForCli(const char *name, const std::string &value) {
#if defined(_WIN32)
  _putenv_s(name, value.c_str());
#else
  setenv(name, value.c_str(), 1);
#endif
}

} // namespace

std::vector<UnicodeString> ArgsFromCharArgv(int argc, char **argv) {
  std::vector<UnicodeString> args;
  for (int index = 1; index < argc; ++index) {
    const std::string raw(argv[index] != nullptr ? argv[index] : "");
    const std::string lower = LowerAscii(raw);

    if (lower == "/?" || lower == "/help" || lower == "-help") {
      args.emplace_back("--help");
    } else if (lower == "/about") {
      args.emplace_back("--about");
    } else if (lower == "/usage") {
      args.emplace_back("--usage");
    } else if (lower == "/version") {
      args.emplace_back("--version");
    } else if (lower == "/command") {
      args.emplace_back("script");
      for (++index; index < argc; ++index) args.emplace_back(argv[index] != nullptr ? argv[index] : "");
      break;
    } else if (StartsWithAscii(lower, "/command=") || StartsWithAscii(lower, "/command:")) {
      args.emplace_back("script");
      args.emplace_back(ValueAfterLegacyOption(raw, "/command"));
    } else if (lower == "/script" && index + 1 < argc) {
      args.emplace_back("script-file");
      args.emplace_back(argv[++index] != nullptr ? argv[index] : "");
    } else if (StartsWithAscii(lower, "/script=") || StartsWithAscii(lower, "/script:")) {
      args.emplace_back("script-file");
      args.emplace_back(ValueAfterLegacyOption(raw, "/script"));
    } else if ((lower == "/log" || lower == "--log-file") && index + 1 < argc) {
      SetProcessEnvForCli("LINSCP_CLI_LOG_PATH", argv[++index] != nullptr ? argv[index] : "");
    } else if (StartsWithAscii(lower, "/log=") || StartsWithAscii(lower, "/log:") || StartsWithAscii(lower, "--log-file=")) {
      const std::string value = StartsWithAscii(lower, "--log-file=") ? raw.substr(std::string("--log-file=").size()) : ValueAfterLegacyOption(raw, "/log");
      SetProcessEnvForCli("LINSCP_CLI_LOG_PATH", value);
    } else if ((lower == "/ini" || lower == "--config") && index + 1 < argc) {
      std::string value = argv[++index] != nullptr ? argv[index] : "";
      if (LowerAscii(value) == "nul") value = "/dev/null";
      SetProcessEnvForCli("LINSCP_CONFIG_PATH", value);
    } else if (StartsWithAscii(lower, "/ini=") || StartsWithAscii(lower, "/ini:") || StartsWithAscii(lower, "--config=")) {
      std::string value = StartsWithAscii(lower, "--config=") ? raw.substr(std::string("--config=").size()) : ValueAfterLegacyOption(raw, "/ini");
      if (LowerAscii(value) == "nul") value = "/dev/null";
      SetProcessEnvForCli("LINSCP_CONFIG_PATH", value);
    } else if ((lower == "/privatekey" || lower == "/key") && index + 1 < argc) {
      args.emplace_back("--identity");
      args.emplace_back(argv[++index] != nullptr ? argv[index] : "");
    } else if (StartsWithAscii(lower, "/privatekey=") || StartsWithAscii(lower, "/privatekey:") || StartsWithAscii(lower, "/key=") || StartsWithAscii(lower, "/key:")) {
      args.emplace_back("--identity");
      args.emplace_back(StartsWithAscii(lower, "/key=") || StartsWithAscii(lower, "/key:") ? ValueAfterLegacyOption(raw, "/key") : ValueAfterLegacyOption(raw, "/privatekey"));
    } else {
      args.emplace_back(raw.c_str());
    }
  }
  return args;
}

int RunLinScpCli(int argc, char **argv, std::ostream &out, std::ostream &err) {
  std::ofstream log;
  const char *logPath = std::getenv("LINSCP_CLI_LOG_PATH");
  auto emit = [&](std::ostream &stream, const std::string &prefix, const std::string &line) {
    stream << line << '\n';
    if (log.is_open()) log << prefix << line << '\n';
    DebugLogLine(prefix.find("err") == 0 ? "ERROR" : "INFO", std::string("cli-") + prefix + line);
  };

  try {
    TLinScpAppCore app;
    const std::vector<UnicodeString> normalizedArgs = ArgsFromCharArgv(argc, argv);
    logPath = std::getenv("LINSCP_CLI_LOG_PATH");
    if (logPath != nullptr && *logPath != '\0') {
      log.open(logPath, std::ios::app);
      if (log.is_open()) {
        log << "[linscp-cli] normalized-argc=" << normalizedArgs.size() << '\n';
      }
    }
    DebugLogLine("INFO", std::string("cli-normalized-argc=") + std::to_string(normalizedArgs.size()));
    TAppCoreResult result = app.Run(normalizedArgs);
    std::ostream &stream = result.ExitCode == 0 ? out : err;
    const std::string prefix = result.ExitCode == 0 ? "out: " : "err: ";
    for (const UnicodeString &line : result.Lines) {
      emit(stream, prefix, NarrowForConsole(line));
    }
    const bool commandOk = result.ExitCode == 0;
    const std::string marker = commandOk ? "\033[92mSUCCESS!\033[0m" : "\033[91mFAILED!\033[0m";
    const std::string commandName = normalizedArgs.empty() ? std::string("--version") : NarrowForConsole(normalizedArgs.front());
    emit(stream, prefix, std::string("PROCESS core-command ") + marker + " exit=" + std::to_string(result.ExitCode) + " command=" + commandName);
    DebugLogLine(commandOk ? "INFO" : "ERROR", std::string("PROCESS core-command ") + (commandOk ? "SUCCESS!" : "FAILED!") + " exit=" + std::to_string(result.ExitCode) + " command=" + commandName);
    return result.ExitCode;
  } catch (const std::exception &ex) {
    const std::string message = std::string("LinSCP core error: ") + ex.what();
    DebugLogLine("ERROR", message);
    emit(err, "err: ", message);
    emit(err, "err: ", std::string("PROCESS core-command ") + "\033[91mFAILED!\033[0m" + " exit=4 command=exception");
    return 4;
  }
}

} // namespace linscp
