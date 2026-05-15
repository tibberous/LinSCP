// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/FileSystems.h"

namespace linscp {

TCustomFileSystem::TCustomFileSystem(TTerminal *ATerminal) : FTerminal(ATerminal) {
  DebugAssert(FTerminal != nullptr);
}

TCustomFileSystem::~TCustomFileSystem() = default;

UnicodeString TCustomFileSystem::GetHomeDirectory() {
  NotImplemented();
}

UnicodeString TCustomFileSystem::CalculateFilesChecksumInitialize(const UnicodeString &Alg) {
  DebugUsedParam(Alg);
  NotImplemented();
}

void TCustomFileSystem::TransferOnDirectory(const UnicodeString &Directory,
                                            const TCopyParamType *CopyParam, int Params) {
  DebugUsedParam(Directory);
  DebugUsedParam(CopyParam);
  DebugUsedParam(Params);
}

void TCustomFileSystem::DirectorySunk(const UnicodeString &DestFullName, const TRemoteFile *File,
                                      const TCopyParamType *CopyParam) {
  DebugUsedParam(DestFullName);
  DebugUsedParam(File);
  DebugUsedParam(CopyParam);
}

} // namespace linscp
