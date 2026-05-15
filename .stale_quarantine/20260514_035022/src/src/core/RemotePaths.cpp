// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/RemotePaths.h"

namespace linscp {

namespace {
const UnicodeString Ellipsis(L"...");

UnicodeString TrimTrailingSlashes(UnicodeString value) {
  while (value.Length() > 1 && value[value.Length()] == L'/') {
    value.SetLength(value.Length() - 1);
  }
  return value;
}

void CutFirstDirectory(UnicodeString &value, bool unix) {
  const UnicodeString sep = unix ? UnicodeString(L"/") : UnicodeString(L"\\");
  if (value == sep) {
    value = L"";
    return;
  }

  bool root = false;
  if (!value.IsEmpty() && value[1] == sep[1]) {
    root = true;
    value.Delete(1, 1);
  }

  if (value.Length() >= 4 && value[1] == L'.' && value.SubString(1, 4) == Ellipsis + sep) {
    value.Delete(1, 4);
  }

  const int pos = value.Pos(sep[1]);
  if (pos != 0) {
    value.Delete(1, pos);
    value = Ellipsis + sep + value;
  } else {
    value = L"";
  }
  if (root) {
    value = sep + value;
  }
}

UnicodeString LocalExtractFilePath(const UnicodeString &path) {
  const int slash = path.LastDelimiter(L"/\\");
  return slash > 0 ? path.SubString(1, slash) : UnicodeString();
}

UnicodeString LocalExtractFileName(const UnicodeString &path) {
  const int slash = path.LastDelimiter(L"/\\");
  return slash > 0 ? path.SubString(slash + 1, path.Length() - slash) : path;
}

} // namespace

bool IsRealFile(const UnicodeString &fileName) {
  return !fileName.IsEmpty() && fileName != ThisDirectory && fileName != ParentDirectory;
}

UnicodeString ReplaceStr(const UnicodeString &text, const UnicodeString &from, const UnicodeString &to) {
  if (from.IsEmpty()) {
    return text;
  }
  std::wstring out = text.str();
  size_t pos = 0;
  while ((pos = out.find(from.str(), pos)) != std::wstring::npos) {
    out.replace(pos, from.str().size(), to.str());
    pos += to.str().size();
  }
  return UnicodeString(std::move(out));
}

UnicodeString AddQuotes(const UnicodeString &text) {
  if (text.IsEmpty()) {
    return L"\"\"";
  }
  bool needsQuotes = false;
  for (wchar_t ch : text.str()) {
    if (std::iswspace(ch) || ch == L'\"') {
      needsQuotes = true;
      break;
    }
  }
  if (!needsQuotes) {
    return text;
  }
  return UnicodeString(L"\"") + ReplaceStr(text, L"\"", L"\"\"") + L"\"";
}

bool EndsText(const UnicodeString &suffix, const UnicodeString &text) {
  if (suffix.Length() > text.Length()) {
    return false;
  }
  return text.SubString(text.Length() - suffix.Length() + 1, suffix.Length()).CompareIC(suffix) == 0;
}

UnicodeString UnixIncludeTrailingBackslash(const UnicodeString &path) {
  if (path.IsEmpty()) {
    return RootDirectory;
  }
  UnicodeString result = path;
  if (result[result.Length()] != L'/') {
    result += L"/";
  }
  return result;
}

UnicodeString UnixExcludeTrailingBackslash(const UnicodeString &path) {
  return TrimTrailingSlashes(path);
}

bool UnixSamePath(const UnicodeString &left, const UnicodeString &right) {
  return UnixExcludeTrailingBackslash(left) == UnixExcludeTrailingBackslash(right);
}

bool UnixIsChildPath(const UnicodeString &parent, const UnicodeString &child) {
  const UnicodeString normalizedParent = UnixIncludeTrailingBackslash(parent);
  const UnicodeString normalizedChild = UnixIncludeTrailingBackslash(child);
  return normalizedChild.SubString(1, normalizedParent.Length()) == normalizedParent;
}

UnicodeString UnixExtractFileDir(const UnicodeString &path) {
  const int pos = path.LastDelimiter(L"/");
  if (pos > 1) {
    return path.SubString(1, pos - 1);
  }
  return (pos == 1) ? UnicodeString(RootDirectory) : UnicodeString();
}

UnicodeString UnixExtractFilePath(const UnicodeString &path) {
  const int pos = path.LastDelimiter(L"/");
  return pos > 0 ? path.SubString(1, pos) : UnicodeString();
}

UnicodeString UnixExtractFileName(const UnicodeString &path) {
  const int pos = path.LastDelimiter(L"/");
  return pos > 0 ? path.SubString(pos + 1, path.Length() - pos) : path;
}

UnicodeString UnixExtractFileExt(const UnicodeString &path) {
  const UnicodeString fileName = UnixExtractFileName(path);
  const int pos = fileName.LastDelimiter(L".");
  return pos > 0 ? fileName.SubString(pos, fileName.Length() - pos + 1) : UnicodeString();
}

UnicodeString ExtractFileName(const UnicodeString &path, bool unix) {
  return unix ? UnixExtractFileName(path) : LocalExtractFileName(path);
}

UnicodeString ExtractShortName(const UnicodeString &path, bool unix) {
  UnicodeString result = ExtractFileName(path, unix);
  return result.IsEmpty() ? path : result;
}

bool IsUnixRootPath(const UnicodeString &path) {
  return path.IsEmpty() || path == RootDirectory;
}

bool IsUnixHiddenFile(const UnicodeString &fileName) {
  return IsRealFile(fileName) && !fileName.IsEmpty() && fileName[1] == L'.';
}

UnicodeString UnixCombinePaths(const UnicodeString &base, const UnicodeString &path) {
  if (path.IsEmpty()) {
    return base;
  }
  if (path[1] == L'/') {
    return UnixExcludeTrailingBackslash(path);
  }
  return UnixIncludeTrailingBackslash(base) + path;
}

UnicodeString AbsolutePath(const UnicodeString &base, const UnicodeString &path) {
  UnicodeString result;
  if (path == ThisDirectory) {
    result = base;
  } else if (path == ParentDirectory) {
    result = UnixExtractFilePath(UnixExcludeTrailingBackslash(base));
  } else if (path.Length() >= 2 && path.SubString(1, 2) == L"./") {
    result = UnixCombinePaths(base, path.SubString(3, path.Length() - 2));
  } else if (path.Length() >= 3 && path.SubString(1, 3) == L"../") {
    result = AbsolutePath(UnixExtractFilePath(UnixExcludeTrailingBackslash(base)), path.SubString(4, path.Length() - 3));
  } else {
    result = UnixCombinePaths(base, path);
  }
  return UnixExcludeTrailingBackslash(result);
}

UnicodeString FromUnixPath(const UnicodeString &path) {
  return ReplaceStr(path, L"/", L"\\");
}

UnicodeString ToUnixPath(const UnicodeString &path) {
  return ReplaceStr(path, L"\\", L"/");
}

UnicodeString MinimizeName(const UnicodeString &fileName, int maxLen, bool unix) {
  UnicodeString drive;
  UnicodeString dir;
  UnicodeString name;
  UnicodeString result = fileName;
  const UnicodeString sep = unix ? UnicodeString(L"/") : UnicodeString(L"\\");

  if (unix) {
    const int pos = result.LastDelimiter(L"/");
    if (pos != 0) {
      dir = result.SubString(1, pos);
      name = result.SubString(pos + 1, result.Length() - pos);
    } else {
      name = result;
    }
  } else {
    dir = LocalExtractFilePath(result);
    name = LocalExtractFileName(result);
    if (dir.Length() >= 2 && dir[2] == L':') {
      drive = dir.SubString(1, 2);
      dir.Delete(1, 2);
    }
  }

  while ((!dir.IsEmpty() || !drive.IsEmpty()) && result.Length() > maxLen) {
    if (dir == sep + Ellipsis + sep) {
      dir = Ellipsis + sep;
    } else if (dir.IsEmpty()) {
      drive = L"";
    } else {
      CutFirstDirectory(dir, unix);
    }
    result = drive + dir + name;
  }

  if (result.Length() > maxLen) {
    result = result.SubString(1, maxLen);
  }
  return result;
}

UnicodeString MakeFileList(TStrings *fileList) {
  UnicodeString result;
  if (fileList == nullptr) {
    return result;
  }
  for (int index = 0; index < fileList->Count(); ++index) {
    AddToList(result, AddQuotes((*fileList)[index]), L" ");
  }
  return result;
}

int GetPartialFileExtLen(const UnicodeString &fileName) {
  if (EndsText(PartialExt, fileName)) {
    return PartialExt.Length();
  }
  const int pos = fileName.LastDelimiter(L".");
  if (pos > 0 && pos < fileName.Length()) {
    if (IsNumber(MidStr(fileName, pos + 1)) && EndsText(PartialExt, fileName.SubString(1, pos - 1))) {
      return PartialExt.Length() + (fileName.Length() - pos + 1);
    }
  }
  return 0;
}

bool SameUserName(const UnicodeString &userName1, const UnicodeString &userName2) {
  UnicodeString left = userName1;
  UnicodeString right = userName2;
  UnicodeString ignored;
  ignored = CutToChar(left, L'@', false);
  left = ignored;
  ignored = CutToChar(right, L'@', false);
  right = ignored;
  return SameText(left, right);
}

} // namespace linscp
