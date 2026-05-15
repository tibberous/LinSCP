#pragma once

#include "linscp/Compat.h"

namespace linscp {

struct TTranslation {
  Word Language = 0;
  Word CharSet = 0;
};

void *CreateFileInfo(UnicodeString FileName);
void FreeFileInfo(void *FileInfo);
PVSFixedFileInfo GetFixedFileInfo(void *FileInfo);
unsigned GetTranslationCount(void *FileInfo);
TTranslation GetTranslation(void *FileInfo, unsigned index);
UnicodeString GetLanguage(Word Language);
UnicodeString GetFileInfoString(void *FileInfo, TTranslation Translation,
                                UnicodeString StringName, bool AllowEmpty = false);

int CalculateCompoundVersion(int MajorVer, int MinorVer, int Release = 0);
int ZeroBuildNumber(int CompoundVersion);
int StrToCompoundVersion(UnicodeString S);
int CompareVersion(UnicodeString V1, UnicodeString V2);

} // namespace linscp
