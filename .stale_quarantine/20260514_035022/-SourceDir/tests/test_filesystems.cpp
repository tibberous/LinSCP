#include "linscp/FileSystems.h"

#include <iostream>

using namespace linscp;

namespace linscp {
struct TLocalFileHandle {};
struct TSpaceAvailable {};
}

class ProbeFileSystem final : public TCustomFileSystem {
public:
  explicit ProbeFileSystem(linscp::TTerminal *terminal) : TCustomFileSystem(terminal) {}

  void Open() override {}
  void Close() override {}
  bool GetActive() override { return true; }
  void CollectUsage() override {}
  void Idle() override {}
  UnicodeString AbsolutePath(UnicodeString Path, bool Local) override {
    return Local ? UnicodeString(L"local:") + Path : Path;
  }
  void AnyCommand(const UnicodeString Command, TCaptureOutputEvent OutputEvent) override {
    if (OutputEvent) {
      OutputEvent(Command, 0);
    }
  }
  void ChangeDirectory(const UnicodeString Directory) override { current_ = Directory; }
  void CachedChangeDirectory(const UnicodeString Directory) override { current_ = Directory; }
  void AnnounceFileListOperation() override {}
  void ChangeFileProperties(const UnicodeString, const TRemoteFile *, const TRemoteProperties *,
                            TChmodSessionAction &) override {}
  bool LoadFilesProperties(TStrings *) override { return false; }
  void CalculateFilesChecksum(const UnicodeString &, TStrings *, TCalculatedChecksumEvent,
                              TFileOperationProgressType *, bool) override {}
  void CopyToLocal(TStrings *, const UnicodeString, const TCopyParamType *, int,
                   TFileOperationProgressType *, TOnceDoneOperation &) override {}
  void CopyToRemote(TStrings *, const UnicodeString, const TCopyParamType *, int,
                    TFileOperationProgressType *, TOnceDoneOperation &) override {}
  void Source(TLocalFileHandle &, const UnicodeString &, UnicodeString &, const TCopyParamType *, int,
              TFileOperationProgressType *, unsigned int, TUploadSessionAction &, bool &) override {}
  void Sink(const UnicodeString &, const TRemoteFile *, const UnicodeString &, UnicodeString &, int,
            const TCopyParamType *, int, TFileOperationProgressType *, unsigned int,
            TDownloadSessionAction &) override {}
  void CreateDirectory(const UnicodeString &, bool) override {}
  void CreateLink(const UnicodeString, const UnicodeString, bool) override {}
  void DeleteFile(const UnicodeString, const TRemoteFile *, int, TRmSessionAction &) override {}
  void CustomCommandOnFile(const UnicodeString, const TRemoteFile *, UnicodeString, int,
                           TCaptureOutputEvent) override {}
  void DoStartup() override {}
  void HomeDirectory() override { current_ = L"/"; }
  bool IsCapable(int) const override { return false; }
  void LookupUsersGroups() override {}
  void ReadCurrentDirectory() override {}
  void ReadDirectory(TRemoteFileList *) override {}
  void ReadFile(const UnicodeString, TRemoteFile *&File) override { File = nullptr; }
  void ReadSymlink(TRemoteFile *, TRemoteFile *&File) override { File = nullptr; }
  void RenameFile(const UnicodeString &, const TRemoteFile *, const UnicodeString &, bool) override {}
  void CopyFile(const UnicodeString &, const TRemoteFile *, const UnicodeString &, bool) override {}
  TStrings *GetFixedPaths() override { return &fixedPaths_; }
  void SpaceAvailable(const UnicodeString, TSpaceAvailable &) override {}
  const TSessionInfo &GetSessionInfo() override { return sessionInfo_; }
  const TFileSystemInfo &GetFileSystemInfo(bool) override { return fileSystemInfo_; }
  bool TemporaryTransferFile(const UnicodeString &) override { return false; }
  bool GetStoredCredentialsTried() override { return false; }
  UnicodeString GetUserName() override { return L"probe"; }
  void GetSupportedChecksumAlgs(TStrings *Algs) override { Algs->Add(L"sha256"); }
  void LockFile(const UnicodeString &, const TRemoteFile *) override {}
  void UnlockFile(const UnicodeString &, const TRemoteFile *) override {}
  void UpdateFromMain(TCustomFileSystem *) override {}
  void ClearCaches() override {}

protected:
  UnicodeString GetCurrentDirectory() override { return current_; }

private:
  UnicodeString current_ = L"/tmp";
  TStrings fixedPaths_;
  TSessionInfo sessionInfo_;
  TFileSystemInfo fileSystemInfo_;
};

int main() {
  TTerminal terminal;
  ProbeFileSystem fs(&terminal);
  if (!fs.GetActive()) {
    return 1;
  }
  fs.ChangeDirectory(L"/home/test");
  if (fs.CurrentDirectory() != L"/home/test") {
    return 2;
  }
  fs.TransferOnDirectory(L"/x", nullptr, 0);
  fs.DirectorySunk(L"/x", nullptr, nullptr);
  bool threw = false;
  try {
    (void)fs.GetHomeDirectory();
  } catch (const std::logic_error &) {
    threw = true;
  }
  if (!threw) {
    return 3;
  }
  TStrings algs;
  fs.GetSupportedChecksumAlgs(&algs);
  if (algs.Count() != 1 || algs[0] != L"sha256") {
    return 4;
  }
  std::cout << "LinSCP FileSystems port smoke test passed\n";
  return 0;
}
