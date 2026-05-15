#include "linscp/SftpFileSystem.h"
#include "linscp/ScpFileSystem.h"
#include "linscp/FtpFileSystem.h"
#include "linscp/WebDAVFileSystem.h"
#include "linscp/S3FileSystem.h"
#include <cassert>

using namespace linscp;

template <typename T>
void exercise(T &fs) {
  fs.Open();
  assert(fs.Active());
  fs.ChangeDirectory(L"/remote");
  assert(fs.AbsolutePath(L"file.txt") == L"/remote/file.txt");
  TRemoteFileList list;
  fs.ReadDirectory(list);
  assert(list.Directory() == L"/remote/");
  fs.Upload(L"local.txt", L"remote.txt");
  fs.Download(L"remote.txt", L"local.txt");
  assert(fs.Operations().size() >= 4);
  assert(!fs.FormatFeatureSummary().IsEmpty());
  fs.Close();
}

int main() {
  TTerminal terminal;
  TSFTPFileSystem sftp(&terminal); exercise(sftp); assert(sftp.SupportsAnyCommand()); assert(sftp.SupportsChecksum());
  TSCPFileSystem scp(&terminal); exercise(scp); assert(scp.SupportsAnyCommand());
  TFTPFileSystem ftp(&terminal); exercise(ftp); assert(ftp.SupportsAnyCommand());
  TWebDAVFileSystem webdav(&terminal); exercise(webdav); assert(webdav.SupportsChecksum());
  TS3FileSystem s3(&terminal); exercise(s3); assert(s3.SupportsRemoteCopy());
  assert(!terminal.LogMessages().empty());
  return 0;
}
