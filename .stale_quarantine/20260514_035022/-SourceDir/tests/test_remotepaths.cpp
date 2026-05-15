#include "linscp/RemotePaths.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  assert(UnixIncludeTrailingBackslash(L"/home/trent") == L"/home/trent/");
  assert(UnixExcludeTrailingBackslash(L"/home/trent///") == L"/home/trent");
  assert(UnixExtractFileDir(L"/home/trent/file.txt") == L"/home/trent");
  assert(UnixExtractFilePath(L"/home/trent/file.txt") == L"/home/trent/");
  assert(UnixExtractFileName(L"/home/trent/file.txt") == L"file.txt");
  assert(UnixExtractFileExt(L"/home/trent/file.txt") == L".txt");
  assert(IsUnixRootPath(L"/"));
  assert(IsUnixHiddenFile(L".ssh"));
  assert(!IsUnixHiddenFile(L".."));
  assert(UnixIsChildPath(L"/home", L"/home/trent/file.txt"));
  assert(AbsolutePath(L"/home/trent/project", L"../other") == L"/home/trent/other");
  assert(ToUnixPath(L"C:\\Temp\\file.txt") == L"C:/Temp/file.txt");
  assert(FromUnixPath(L"/tmp/file.txt") == L"\\tmp\\file.txt");
  assert(GetPartialFileExtLen(L"upload.filepart") == PartialExt.Length());
  assert(GetPartialFileExtLen(L"upload.filepart.7") == PartialExt.Length() + 2);
  assert(SameUserName(L"trent@example.com", L"trent"));

  TStringList files;
  files.Add(L"plain.txt");
  files.Add(L"two words.txt");
  assert(MakeFileList(&files) == L"plain.txt \"two words.txt\"");

  UnicodeString minimized = MinimizeName(L"/alpha/beta/gamma/delta/file.txt", 20, true);
  assert(minimized.Length() <= 20);
  assert(minimized.Pos(L"file.txt") > 0);

  std::cout << "LinSCP RemotePaths port smoke test passed" << std::endl;
  return 0;
}
