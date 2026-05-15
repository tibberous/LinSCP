// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/FileInfo.h"

namespace linscp {

namespace {
struct LinuxFileInfoBlock {
  VSFixedFileInfo fixed{};
};
} // namespace

void *CreateFileInfo(UnicodeString FileName) {
  // Original Windows clients read VERSIONINFO resources with GetFileVersionInfo.
  // ELF binaries do not have an equivalent portable block, so this pass returns
  // nullptr until the Linux metadata backend is designed.
  DebugUsedParam(FileName);
  return nullptr;
}

void FreeFileInfo(void *FileInfo) { delete static_cast<LinuxFileInfoBlock *>(FileInfo); }

PVSFixedFileInfo GetFixedFileInfo(void *FileInfo) {
  if (FileInfo == nullptr) {
    throw Exception(L"Fixed file info not available");
  }
  return &static_cast<LinuxFileInfoBlock *>(FileInfo)->fixed;
}

unsigned GetTranslationCount(void *FileInfo) {
  if (FileInfo == nullptr) {
    throw Exception(L"File info translations not available");
  }
  return 0;
}

TTranslation GetTranslation(void *FileInfo, unsigned index) {
  DebugUsedParam(index);
  if (FileInfo == nullptr) {
    throw Exception(L"File info translations not available");
  }
  throw Exception(L"Specified translation not available");
}

UnicodeString GetLanguage(Word Language) { return UnicodeString(L"lang-") + IntToHex(Language, 4); }

UnicodeString GetFileInfoString(void *FileInfo, TTranslation Translation,
                                UnicodeString StringName, bool AllowEmpty) {
  DebugUsedParam(Translation);
  DebugUsedParam(StringName);
  if (FileInfo == nullptr) {
    if (!AllowEmpty) {
      throw Exception(L"Specified file info string not available");
    }
    return UnicodeString();
  }
  return UnicodeString();
}

int CalculateCompoundVersion(int MajorVer, int MinorVer, int Release) {
  int CompoundVer = 10000 * (Release + 100 * (MinorVer + 100 * MajorVer));
  return CompoundVer;
}

int ZeroBuildNumber(int CompoundVersion) { return (CompoundVersion / 10000 * 10000); }

int StrToCompoundVersion(UnicodeString S) {
  int MajorVer = Min(StrToInt(CutToChar(S, L'.', false)), 99);
  int MinorVer = Min(StrToInt(CutToChar(S, L'.', false)), 99);
  int Release = S.IsEmpty() ? 0 : Min(StrToInt(CutToChar(S, L'.', false)), 99);
  return CalculateCompoundVersion(MajorVer, MinorVer, Release);
}

int CompareVersion(UnicodeString V1, UnicodeString V2) {
  int Result = 0;
  while ((Result == 0) && (!V1.IsEmpty() || !V2.IsEmpty())) {
    int C1 = StrToIntDef(CutToChar(V1, L'.', false), 0);
    int C2 = StrToIntDef(CutToChar(V2, L'.', false), 0);
    Result = CompareValue(C1, C2);
  }
  return Result;
}

} // namespace linscp
