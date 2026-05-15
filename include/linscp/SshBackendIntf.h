#pragma once

#include "linscp/Compat.h"

#include <cstdint>
#include <vector>

namespace linscp {

struct ssh_cipher { const char *name = nullptr; };
struct ssh_compressor { const char *name = nullptr; };
struct ssh_decompressor { const char *name = nullptr; };
struct Backend_vtable {};
struct Backend {};
struct Conf {};
struct callback_set {};
class TSecureShell;
class TSessionData;

struct ScpSeat {
  explicit ScpSeat(TSecureShell *SecureShell = nullptr);
  TSecureShell *SecureShell;
};

struct TOpenSshRemoteEntry {
  UnicodeString Name;
  UnicodeString LinkTarget;
  UnicodeString RawListing;
  bool Directory = false;
  bool Symlink = false;
  std::int64_t Size = 0;
};

struct TOpenSshListResult {
  bool Attempted = false;
  bool BackendAvailable = false;
  bool Success = false;
  int ExitCode = 0;
  UnicodeString Directory = L"/";
  UnicodeString Error;
  std::vector<UnicodeString> LogLines;
  std::vector<UnicodeString> OutputLines;
  std::vector<TOpenSshRemoteEntry> Entries;
};

enum class TTransferConflictPolicy {
  Overwrite,
  SkipExisting,
  FailIfExists
};

UnicodeString TransferConflictPolicyName(TTransferConflictPolicy policy);

struct TOpenSshTransferResult {
  bool Attempted = false;
  bool BackendAvailable = false;
  bool Success = false;
  int ExitCode = 0;
  bool Recursive = false;
  bool Resume = false;
  bool PreserveTimes = false;
  bool Skipped = false;
  bool ConflictDetected = false;
  TTransferConflictPolicy ConflictPolicy = TTransferConflictPolicy::Overwrite;
  UnicodeString Direction;
  UnicodeString LocalPath;
  UnicodeString RemotePath;
  UnicodeString ConflictPath;
  long long SpeedLimitKbps = 0;
  UnicodeString Error;
  std::vector<UnicodeString> LogLines;
  std::vector<UnicodeString> OutputLines;
};

struct TOpenSshRemoteCommandResult {
  bool Attempted = false;
  bool BackendAvailable = false;
  bool Success = false;
  int ExitCode = 0;
  UnicodeString Action;
  UnicodeString Path;
  UnicodeString NewPath;
  UnicodeString Error;
  std::vector<UnicodeString> LogLines;
};

struct TOpenSshShellCommandResult {
  bool Attempted = false;
  bool BackendAvailable = false;
  bool Success = false;
  int ExitCode = 0;
  UnicodeString Command;
  UnicodeString Error;
  std::vector<UnicodeString> LogLines;
  std::vector<UnicodeString> OutputLines;
};

void SshBackendInitialize();
void SshBackendFinalize();
void DontSaveRandomSeed();
UnicodeString GetCipherName(const ssh_cipher *Cipher);
UnicodeString GetCompressorName(const ssh_compressor *Compressor);
UnicodeString GetDecompressorName(const ssh_decompressor *Decompressor);
void SshBackendDefaults(Conf *conf);
int GetCipherGroup(const ssh_cipher *TheCipher);
bool SshBackendInitialized();
bool SshBackendShouldSaveRandomSeed();
TOpenSshListResult ListOpenSshSftpDirectory(const TSessionData &session, const UnicodeString &directory);
TOpenSshTransferResult TransferOpenSshSftpFile(const TSessionData &session, const UnicodeString &direction, const UnicodeString &localPath, const UnicodeString &remotePath, bool recursive = false, bool resume = false, bool preserveTimes = false, TTransferConflictPolicy conflictPolicy = TTransferConflictPolicy::Overwrite, long long speedLimitKbps = 0);
TOpenSshTransferResult TransferOpenSshScpFile(const TSessionData &session, const UnicodeString &direction, const UnicodeString &localPath, const UnicodeString &remotePath, bool recursive = false, bool preserveTimes = false, TTransferConflictPolicy conflictPolicy = TTransferConflictPolicy::Overwrite, long long speedLimitKbps = 0);
TOpenSshRemoteCommandResult RunOpenSshSftpRemoteCommand(const TSessionData &session, const UnicodeString &action, const UnicodeString &path, const UnicodeString &newPath = UnicodeString());
TOpenSshShellCommandResult RunOpenSshShellCommand(const TSessionData &session, const UnicodeString &commandText);

} // namespace linscp
