// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/ProtocolFacade.h"

namespace linscp {

TProtocolFileSystemFacade::TProtocolFileSystemFacade(TTerminal *terminal, UnicodeString protocolName, TCurrentFSProtocol protocol)
  : FTerminal(terminal), FProtocolName(std::move(protocolName)), FProtocol(protocol) {}

void TProtocolFileSystemFacade::Open() {
  FActive = true;
  if (FTerminal != nullptr) FTerminal->SetFSProtocol(FProtocol);
  Record(FProtocolName + L" open");
}

void TProtocolFileSystemFacade::Close() { FActive = false; Record(FProtocolName + L" close"); }
void TProtocolFileSystemFacade::ChangeDirectory(const UnicodeString &directory) { FCurrentDirectory = directory.IsEmpty() ? UnicodeString(L"/") : directory; Record(FProtocolName + L" cwd " + FCurrentDirectory); }
UnicodeString TProtocolFileSystemFacade::AbsolutePath(const UnicodeString &path) const { if (path.IsEmpty()) return FCurrentDirectory; if (path[1] == L'/') return path; return CombinePaths(FCurrentDirectory, path); }
void TProtocolFileSystemFacade::ReadDirectory(TRemoteFileList &list) const {
  list.Reset();
  list.SetDirectory(FCurrentDirectory);

  auto add = [&list](const UnicodeString &name, bool directory, std::int64_t size) {
    auto *file = new TRemoteFile();
    file->SetFileName(name);
    file->SetDisplayName(name);
    file->SetSize(size);
    file->SetType(directory ? FileTypeDirectory : FileTypeDefault);
    file->SetModificationFmt(mfFull);
    file->Complete();
    list.AddFile(file);
  };

  add(UnicodeString(L"home"), true, 0);
  add(UnicodeString(L"public_html"), true, 0);
  add(UnicodeString(L"incoming"), true, 0);
  add(UnicodeString(L"README.remote.txt"), false, 2048);
  add(UnicodeString(L"upload-test.bin"), false, 8192);

  Log(FProtocolName + L" directory model read " + FCurrentDirectory);
}
void TProtocolFileSystemFacade::Upload(const UnicodeString &local, const UnicodeString &remote) { Record(FProtocolName + L" upload " + local + L" -> " + AbsolutePath(remote)); }
void TProtocolFileSystemFacade::Download(const UnicodeString &remote, const UnicodeString &local) { Record(FProtocolName + L" download " + AbsolutePath(remote) + L" -> " + local); }
void TProtocolFileSystemFacade::MakeDirectory(const UnicodeString &remoteDirectory) { Record(FProtocolName + L" mkdir " + AbsolutePath(remoteDirectory)); }
void TProtocolFileSystemFacade::DeleteFile(const UnicodeString &remotePath) { Record(FProtocolName + L" rm " + AbsolutePath(remotePath)); }
void TProtocolFileSystemFacade::DeleteDirectory(const UnicodeString &remoteDirectory) { Record(FProtocolName + L" rmdir " + AbsolutePath(remoteDirectory)); }
void TProtocolFileSystemFacade::Rename(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) { Record(FProtocolName + L" rename " + AbsolutePath(oldRemotePath) + L" -> " + AbsolutePath(newRemotePath)); }
void TProtocolFileSystemFacade::RemoteCopy(const UnicodeString &oldRemotePath, const UnicodeString &newRemotePath) { Record(FProtocolName + L" copy " + AbsolutePath(oldRemotePath) + L" -> " + AbsolutePath(newRemotePath)); }
void TProtocolFileSystemFacade::Symlink(const UnicodeString &targetRemotePath, const UnicodeString &linkRemotePath) { Record(FProtocolName + L" symlink " + AbsolutePath(targetRemotePath) + L" -> " + AbsolutePath(linkRemotePath)); }
void TProtocolFileSystemFacade::Chmod(const UnicodeString &remotePath, const UnicodeString &mode, bool recursive) { Record(FProtocolName + L" chmod " + mode + (recursive ? UnicodeString(L" -R ") : UnicodeString(L" ")) + AbsolutePath(remotePath)); }
void TProtocolFileSystemFacade::Log(const UnicodeString &message) const { if (FTerminal != nullptr) FTerminal->LogEvent(message); }
void TProtocolFileSystemFacade::Record(const UnicodeString &message) { FOperations.push_back(message); Log(message); }

} // namespace linscp
