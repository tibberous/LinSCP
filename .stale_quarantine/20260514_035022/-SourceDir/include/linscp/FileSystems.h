#pragma once

#include "linscp/Compat.h"
#include "linscp/TerminalFwd.h"
#include "linscp/Exceptions.h"


namespace linscp {

class TRights;
class TRemoteFile;
class TRemoteFileList;
class TCopyParamType;
class TFileOperationProgressType;
class TRemoteProperties;
struct TSpaceAvailable;
struct TLocalFileHandle;
struct TSessionInfo {};
struct TFileSystemInfo {};

using TCaptureOutputEvent = void (*)(const UnicodeString &, int);
using TCalculatedChecksumEvent = void (*)(const UnicodeString &, const UnicodeString &, const UnicodeString &);


class TChmodSessionAction {};
class TUploadSessionAction {};
class TDownloadSessionAction {};
class TRmSessionAction {};

enum TFSCommand {
  fsNull = 0,
  fsVarValue,
  fsLastLine,
  fsFirstLine,
  fsCurrentDirectory,
  fsChangeDirectory,
  fsListDirectory,
  fsListCurrentDirectory,
  fsListFile,
  fsLookupUsersGroups,
  fsCopyToRemote,
  fsCopyToLocal,
  fsDeleteFile,
  fsRenameFile,
  fsCreateDirectory,
  fsChangeMode,
  fsChangeGroup,
  fsChangeOwner,
  fsHomeDirectory,
  fsUnset,
  fsUnalias,
  fsCreateLink,
  fsCopyFile,
  fsAnyCommand,
  fsLang,
  fsReadSymlink,
  fsChangeProperties,
  fsMoveFile,
  fsLock
};

const int dfNoRecursive = 0x01;
const int dfAlternative = 0x02;
const int dfForceDelete = 0x04;

class TCustomFileSystem {
public:
  virtual ~TCustomFileSystem();

  virtual void Open() = 0;
  virtual void Close() = 0;
  virtual bool GetActive() = 0;
  virtual void CollectUsage() = 0;
  virtual void Idle() = 0;
  virtual UnicodeString AbsolutePath(UnicodeString Path, bool Local) = 0;
  virtual void AnyCommand(const UnicodeString Command, TCaptureOutputEvent OutputEvent) = 0;
  virtual void ChangeDirectory(const UnicodeString Directory) = 0;
  virtual void CachedChangeDirectory(const UnicodeString Directory) = 0;
  virtual void AnnounceFileListOperation() = 0;
  virtual void ChangeFileProperties(const UnicodeString FileName, const TRemoteFile *File,
                                    const TRemoteProperties *Properties, TChmodSessionAction &Action) = 0;
  virtual bool LoadFilesProperties(TStrings *FileList) = 0;
  virtual UnicodeString CalculateFilesChecksumInitialize(const UnicodeString &Alg);
  virtual void CalculateFilesChecksum(const UnicodeString &Alg, TStrings *FileList,
                                      TCalculatedChecksumEvent OnCalculatedChecksum,
                                      TFileOperationProgressType *OperationProgress,
                                      bool FirstLevel) = 0;
  virtual void CopyToLocal(TStrings *FilesToCopy, const UnicodeString TargetDir,
                           const TCopyParamType *CopyParam, int Params,
                           TFileOperationProgressType *OperationProgress,
                           TOnceDoneOperation &OnceDoneOperation) = 0;
  virtual void CopyToRemote(TStrings *FilesToCopy, const UnicodeString TargetDir,
                            const TCopyParamType *CopyParam, int Params,
                            TFileOperationProgressType *OperationProgress,
                            TOnceDoneOperation &OnceDoneOperation) = 0;
  virtual void TransferOnDirectory(const UnicodeString &Directory,
                                   const TCopyParamType *CopyParam, int Params);
  virtual void Source(TLocalFileHandle &Handle, const UnicodeString &TargetDir,
                      UnicodeString &DestFileName, const TCopyParamType *CopyParam, int Params,
                      TFileOperationProgressType *OperationProgress, unsigned int Flags,
                      TUploadSessionAction &Action, bool &ChildError) = 0;
  virtual void DirectorySunk(const UnicodeString &DestFullName, const TRemoteFile *File,
                             const TCopyParamType *CopyParam);
  virtual void Sink(const UnicodeString &FileName, const TRemoteFile *File,
                    const UnicodeString &TargetDir, UnicodeString &DestFileName, int Attrs,
                    const TCopyParamType *CopyParam, int Params,
                    TFileOperationProgressType *OperationProgress, unsigned int Flags,
                    TDownloadSessionAction &Action) = 0;
  virtual void CreateDirectory(const UnicodeString &DirName, bool Encrypt) = 0;
  virtual void CreateLink(const UnicodeString FileName, const UnicodeString PointTo, bool Symbolic) = 0;
  virtual void DeleteFile(const UnicodeString FileName, const TRemoteFile *File, int Params,
                          TRmSessionAction &Action) = 0;
  virtual void CustomCommandOnFile(const UnicodeString FileName, const TRemoteFile *File,
                                   UnicodeString Command, int Params,
                                   TCaptureOutputEvent OutputEvent) = 0;
  virtual void DoStartup() = 0;
  virtual void HomeDirectory() = 0;
  virtual UnicodeString GetHomeDirectory();
  virtual bool IsCapable(int Capability) const = 0;
  virtual void LookupUsersGroups() = 0;
  virtual void ReadCurrentDirectory() = 0;
  virtual void ReadDirectory(TRemoteFileList *FileList) = 0;
  virtual void ReadFile(const UnicodeString FileName, TRemoteFile *&File) = 0;
  virtual void ReadSymlink(TRemoteFile *SymLinkFile, TRemoteFile *&File) = 0;
  virtual void RenameFile(const UnicodeString &FileName, const TRemoteFile *File,
                          const UnicodeString &NewName, bool Overwrite) = 0;
  virtual void CopyFile(const UnicodeString &FileName, const TRemoteFile *File,
                        const UnicodeString &NewName, bool Overwrite) = 0;
  virtual TStrings *GetFixedPaths() = 0;
  virtual void SpaceAvailable(const UnicodeString Path, TSpaceAvailable &ASpaceAvailable) = 0;
  virtual const TSessionInfo &GetSessionInfo() = 0;
  virtual const TFileSystemInfo &GetFileSystemInfo(bool Retrieve) = 0;
  virtual bool TemporaryTransferFile(const UnicodeString &FileName) = 0;
  virtual bool GetStoredCredentialsTried() = 0;
  virtual UnicodeString GetUserName() = 0;
  virtual void GetSupportedChecksumAlgs(TStrings *Algs) = 0;
  virtual void LockFile(const UnicodeString &FileName, const TRemoteFile *File) = 0;
  virtual void UnlockFile(const UnicodeString &FileName, const TRemoteFile *File) = 0;
  virtual void UpdateFromMain(TCustomFileSystem *MainFileSystem) = 0;
  virtual void ClearCaches() = 0;

  UnicodeString CurrentDirectory() { return GetCurrentDirectory(); }

protected:
  explicit TCustomFileSystem(TTerminal *ATerminal);
  virtual UnicodeString GetCurrentDirectory() = 0;

  TTerminal *FTerminal;
};

} // namespace linscp
