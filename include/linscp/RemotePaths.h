#pragma once

#include "linscp/Compat.h"
#include "linscp/RemoteTokens.h"

namespace linscp {

const UnicodeString ParentDirectory(L"..");
const UnicodeString ThisDirectory(L".");

bool IsRealFile(const UnicodeString &fileName);
bool IsUnixRootPath(const UnicodeString &path);
bool IsUnixHiddenFile(const UnicodeString &fileName);
bool UnixSamePath(const UnicodeString &left, const UnicodeString &right);
bool UnixIsChildPath(const UnicodeString &parent, const UnicodeString &child);

UnicodeString UnixIncludeTrailingBackslash(const UnicodeString &path);
UnicodeString UnixExcludeTrailingBackslash(const UnicodeString &path);
UnicodeString UnixExtractFileDir(const UnicodeString &path);
UnicodeString UnixExtractFilePath(const UnicodeString &path);
UnicodeString UnixExtractFileName(const UnicodeString &path);
UnicodeString UnixExtractFileExt(const UnicodeString &path);
UnicodeString ExtractFileName(const UnicodeString &path, bool unix);
UnicodeString ExtractShortName(const UnicodeString &path, bool unix);
UnicodeString UnixCombinePaths(const UnicodeString &base, const UnicodeString &path);
UnicodeString AbsolutePath(const UnicodeString &base, const UnicodeString &path);
UnicodeString FromUnixPath(const UnicodeString &path);
UnicodeString ToUnixPath(const UnicodeString &path);
UnicodeString MinimizeName(const UnicodeString &fileName, int maxLen, bool unix);
UnicodeString MakeFileList(TStrings *fileList);
int GetPartialFileExtLen(const UnicodeString &fileName);
bool SameUserName(const UnicodeString &userName1, const UnicodeString &userName2);

UnicodeString AddQuotes(const UnicodeString &text);
UnicodeString ReplaceStr(const UnicodeString &text, const UnicodeString &from, const UnicodeString &to);
bool EndsText(const UnicodeString &suffix, const UnicodeString &text);
bool IsNumber(const UnicodeString &text);
UnicodeString MidStr(const UnicodeString &text, int oneBasedStart);

} // namespace linscp
