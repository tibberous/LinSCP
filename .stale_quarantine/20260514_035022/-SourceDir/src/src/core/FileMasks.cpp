// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/FileMasks.h"

#include <cctype>

namespace linscp {

const wchar_t IncludeExcludeFileMasksDelimiter = L'|';
const wchar_t TCustomCommand::NoQuote = L'\0';
const UnicodeString TCustomCommand::Quotes = L"'\"";

EFileMasksException::EFileMasksException(UnicodeString message, int errorStart, int errorLen)
    : Exception(message), ErrorStart(errorStart), ErrorLen(errorLen) {}

TFileMasks::TParams::TParams() = default;

UnicodeString TFileMasks::TParams::ToString() const {
  return L"size=" + IntToStr(static_cast<int>(Size)) + L";mod=" + IntToStr(static_cast<int>(Modification));
}

TFileMasks::TFileMasks() { Parse(); }
TFileMasks::TFileMasks(int forceDirectoryMasks) : FForceDirectoryMasks(forceDirectoryMasks) { Parse(); }
TFileMasks::TFileMasks(const TFileMasks &source) { *this = source; }
TFileMasks::TFileMasks(const UnicodeString &masks) : FStr(masks) { Parse(); }
TFileMasks::~TFileMasks() = default;

TFileMasks &TFileMasks::operator=(const TFileMasks &source) {
  if (this == &source) {
    return *this;
  }
  FForceDirectoryMasks = source.FForceDirectoryMasks;
  FStr = source.FStr;
  FNoImplicitMatchWithDirExcludeMask = source.FNoImplicitMatchWithDirExcludeMask;
  FAllDirsAreImplicitlyIncluded = source.FAllDirsAreImplicitlyIncluded;
  FLocalRoot = source.FLocalRoot;
  FRemoteRoot = source.FRemoteRoot;
  FParsed = source.FParsed;
  for (auto &list : FMasksStr) {
    list.reset();
  }
  return *this;
}

TFileMasks &TFileMasks::operator=(const UnicodeString &masks) {
  SetMask(masks);
  return *this;
}

bool TFileMasks::operator==(const TFileMasks &other) const { return FStr == other.FStr; }
bool TFileMasks::operator==(const UnicodeString &text) const { return FStr == text; }

bool TFileMasks::IsMask(const UnicodeString mask) {
  return mask.Pos(L'*') > 0 || mask.Pos(L'?') > 0 || mask.Pos(IncludeExcludeFileMasksDelimiter) > 0 || mask.Pos(L';') > 0;
}

UnicodeString TFileMasks::EscapeMask(const UnicodeString &text) {
  UnicodeString out;
  for (wchar_t ch : text.str()) {
    if (ch == L'\\' || ch == L'*' || ch == L'?' || ch == IncludeExcludeFileMasksDelimiter || ch == L';') {
      out += L'\\';
    }
    out += ch;
  }
  return out;
}

UnicodeString TFileMasks::NormalizeMask(const UnicodeString &mask, const UnicodeString &anyMask) {
  UnicodeString result = mask.Trim();
  if (result.IsEmpty()) {
    return anyMask.IsEmpty() ? UnicodeString(L"*") : anyMask;
  }
  return result;
}

UnicodeString TFileMasks::ComposeMaskStr(TStrings *masksStr, bool directory) {
  if (masksStr == nullptr || masksStr->Count() == 0) {
    return UnicodeString();
  }
  UnicodeString result;
  for (int index = 0; index < masksStr->Count(); ++index) {
    if (!result.IsEmpty()) {
      result += L";";
    }
    result += (*masksStr)[index];
    if (directory && !EndsStr(L'/', result)) {
      result += L"/";
    }
  }
  return result;
}

UnicodeString TFileMasks::ComposeMaskStr(TStrings *includeFileMasksStr, TStrings *excludeFileMasksStr,
                                         TStrings *includeDirectoryMasksStr, TStrings *excludeDirectoryMasksStr) {
  UnicodeString include = ComposeMaskStr(includeFileMasksStr, false);
  UnicodeString includeDirs = ComposeMaskStr(includeDirectoryMasksStr, true);
  if (!includeDirs.IsEmpty()) {
    if (!include.IsEmpty()) include += L";";
    include += includeDirs;
  }
  UnicodeString exclude = ComposeMaskStr(excludeFileMasksStr, false);
  UnicodeString excludeDirs = ComposeMaskStr(excludeDirectoryMasksStr, true);
  if (!excludeDirs.IsEmpty()) {
    if (!exclude.IsEmpty()) exclude += L";";
    exclude += excludeDirs;
  }
  return exclude.IsEmpty() ? include : include + UnicodeString(IncludeExcludeFileMasksDelimiter) + exclude;
}

void TFileMasks::SetMask(const UnicodeString &mask) {
  FStr = NormalizeMask(mask);
  Parse();
}

std::vector<UnicodeString> TFileMasks::SplitMaskList(const UnicodeString &text) {
  std::vector<UnicodeString> out;
  UnicodeString token;
  bool escaping = false;
  for (wchar_t ch : text.str()) {
    if (escaping) {
      token += ch;
      escaping = false;
    } else if (ch == L'\\') {
      escaping = true;
    } else if (ch == L';' || ch == L',' || ch == L'\n' || ch == L'\r' || ch == L'\t') {
      token = token.Trim();
      if (!token.IsEmpty()) out.push_back(token);
      token = L"";
    } else {
      token += ch;
    }
  }
  token = token.Trim();
  if (!token.IsEmpty()) out.push_back(token);
  return out;
}

bool TFileMasks::LooksDirectoryMask(const UnicodeString &mask) {
  return EndsStr(L'/', mask) || EndsStr(L'\\', mask);
}

UnicodeString TFileMasks::TrimDirectoryMarker(UnicodeString mask) {
  while (!mask.IsEmpty() && (EndsStr(L'/', mask) || EndsStr(L'\\', mask))) {
    mask.Delete(mask.Length(), 1);
  }
  return mask;
}

void TFileMasks::Parse() {
  FParsed = ParsedMasks{};
  for (auto &list : FMasksStr) {
    list.reset();
  }

  UnicodeString includePart = FStr;
  UnicodeString excludePart;
  int delimiter = includePart.Pos(IncludeExcludeFileMasksDelimiter);
  if (delimiter > 0) {
    excludePart = includePart.SubString(delimiter + 1, includePart.Length());
    includePart = includePart.SubString(1, delimiter - 1);
  }

  for (UnicodeString mask : SplitMaskList(includePart)) {
    const bool directory = FForceDirectoryMasks || LooksDirectoryMask(mask);
    mask = TrimDirectoryMarker(mask);
    if (!mask.IsEmpty()) {
      (directory ? FParsed.includeDirs : FParsed.includeFiles).push_back(mask);
    }
  }
  for (UnicodeString mask : SplitMaskList(excludePart)) {
    const bool directory = FForceDirectoryMasks || LooksDirectoryMask(mask);
    mask = TrimDirectoryMarker(mask);
    if (!mask.IsEmpty()) {
      (directory ? FParsed.excludeDirs : FParsed.excludeFiles).push_back(mask);
    }
  }
}

UnicodeString TFileMasks::BaseName(const UnicodeString &path) {
  int slash = path.LastDelimiter(L'/');
  int backslash = path.LastDelimiter(L'\\');
  int pos = std::max(slash, backslash);
  return pos > 0 ? path.SubString(pos + 1, path.Length()) : path;
}

static bool wildcardMatchRec(const std::wstring &pattern, size_t pi, const std::wstring &text, size_t ti) {
  while (pi < pattern.size()) {
    wchar_t pc = static_cast<wchar_t>(std::towlower(pattern[pi]));
    if (pc == L'*') {
      while (pi + 1 < pattern.size() && pattern[pi + 1] == L'*') ++pi;
      if (pi + 1 == pattern.size()) return true;
      for (size_t next = ti; next <= text.size(); ++next) {
        if (wildcardMatchRec(pattern, pi + 1, text, next)) return true;
      }
      return false;
    }
    if (ti >= text.size()) return false;
    wchar_t tc = static_cast<wchar_t>(std::towlower(text[ti]));
    if (pc != L'?' && pc != tc) return false;
    ++pi;
    ++ti;
  }
  return ti == text.size();
}

bool TFileMasks::MaskMatches(const UnicodeString &mask, const UnicodeString &value) {
  UnicodeString effective = mask.IsEmpty() ? UnicodeString(L"*") : mask;
  return wildcardMatchRec(effective.str(), 0, value.str(), 0);
}

bool TFileMasks::MaskListMatches(const std::vector<UnicodeString> &masks, const UnicodeString &fileName, const UnicodeString &baseName) {
  for (const UnicodeString &mask : masks) {
    if (MaskMatches(mask, fileName) || MaskMatches(mask, baseName)) {
      return true;
    }
  }
  return false;
}

bool TFileMasks::MatchesFileName(const UnicodeString &fileName, bool directory, const TParams *params) const {
  DebugUsedParam(params);
  const UnicodeString base = BaseName(fileName);
  const auto &includes = directory ? FParsed.includeDirs : FParsed.includeFiles;
  const auto &excludes = directory ? FParsed.excludeDirs : FParsed.excludeFiles;

  if (MaskListMatches(excludes, fileName, base)) {
    return false;
  }

  if (directory && FAllDirsAreImplicitlyIncluded) {
    return true;
  }

  if (includes.empty()) {
    return true;
  }
  return MaskListMatches(includes, fileName, base);
}

bool TFileMasks::Matches(const UnicodeString fileName, bool local, bool directory, const TParams *params) const {
  bool implicitMatch = false;
  return Matches(fileName, local, directory, params, false, implicitMatch);
}

bool TFileMasks::Matches(const UnicodeString fileName, bool local, bool directory, const TParams *params,
                         bool recurseInclude, bool &implicitMatch) const {
  DebugUsedParam(local);
  implicitMatch = false;
  const bool result = MatchesFileName(fileName, directory, params);
  if (!result && directory && recurseInclude && !FNoImplicitMatchWithDirExcludeMask) {
    implicitMatch = true;
    return true;
  }
  return result;
}

void TFileMasks::SetRoots(const UnicodeString &localRoot, const UnicodeString &remoteRoot) {
  FLocalRoot = localRoot;
  FRemoteRoot = remoteRoot;
}

void TFileMasks::SetRoots(TStrings *localFileList, const UnicodeString &remoteRoot) {
  FLocalRoot = (localFileList != nullptr && localFileList->Count() > 0) ? (*localFileList)[0] : UnicodeString();
  FRemoteRoot = remoteRoot;
}

void TFileMasks::SetRoots(const UnicodeString &localRoot, TStrings *remoteFileList) {
  FLocalRoot = localRoot;
  FRemoteRoot = (remoteFileList != nullptr && remoteFileList->Count() > 0) ? (*remoteFileList)[0] : UnicodeString();
}

TStrings *TFileMasks::GetMasksStr(int index) const {
  if (index < 0 || index >= 4) {
    throw std::out_of_range("TFileMasks::GetMasksStr index");
  }
  if (!FMasksStr[index]) {
    FMasksStr[index] = std::make_unique<TStringList>();
    const std::vector<UnicodeString> *src = nullptr;
    switch (index) {
      case 0: src = &FParsed.includeFiles; break;
      case 1: src = &FParsed.excludeFiles; break;
      case 2: src = &FParsed.includeDirs; break;
      case 3: src = &FParsed.excludeDirs; break;
      default: break;
    }
    if (src != nullptr) {
      for (const UnicodeString &mask : *src) {
        FMasksStr[index]->Add(mask);
      }
    }
  }
  return FMasksStr[index].get();
}

UnicodeString MaskFileName(UnicodeString fileName, const UnicodeString mask) {
  if (mask.IsEmpty() || mask == L"*") {
    return fileName;
  }
  if (!TFileMasks::IsMask(mask)) {
    return mask;
  }
  UnicodeString result;
  int sourceIndex = 1;
  for (int index = 1; index <= mask.Length(); ++index) {
    wchar_t ch = mask[index];
    if (ch == L'*') {
      result += fileName.SubString(sourceIndex, fileName.Length());
      sourceIndex = fileName.Length() + 1;
    } else if (ch == L'?') {
      if (sourceIndex <= fileName.Length()) {
        result += fileName[sourceIndex++];
      }
    } else {
      result += ch;
    }
  }
  return result;
}

bool IsFileNameMask(const UnicodeString &mask) { return TFileMasks::IsMask(mask); }
bool IsEffectiveFileNameMask(const UnicodeString &mask) { return !mask.IsEmpty() && TFileMasks::IsMask(mask); }
UnicodeString DelimitFileNameMask(UnicodeString mask) { return mask.Pos(L' ') > 0 ? UnicodeString(L"\"") + mask + L"\"" : mask; }

UnicodeString TCustomCommand::Escape(const UnicodeString &text) {
  UnicodeString out;
  for (wchar_t ch : text.str()) {
    if (ch == L'%') out += L'%';
    out += ch;
  }
  return out;
}

void TCustomCommand::Validate(const UnicodeString &command) {
  DebugUsedParam(command);
}

bool TCustomCommand::HasAnyPatterns(const UnicodeString &command) { return command.Pos(L'%') > 0; }

UnicodeString TCustomCommand::Complete(const UnicodeString &command, bool lastPass) {
  DebugUsedParam(lastPass);
  UnicodeString result;
  for (int index = 1; index <= command.Length(); ++index) {
    if (command[index] == L'%' && index < command.Length()) {
      UnicodeString pattern = command.SubString(index, 2);
      UnicodeString replacement;
      bool delimit = false;
      if (PatternReplacement(index, pattern, replacement, delimit)) {
        if (delimit) DelimitReplacement(replacement, L'\"');
        result += replacement;
        ++index;
        continue;
      }
    }
    result += command[index];
  }
  return result;
}

void TCustomCommand::DelimitReplacement(UnicodeString &replacement, wchar_t quote) {
  if (quote != NoQuote) {
    replacement = UnicodeString(quote) + replacement + UnicodeString(quote);
  }
}

TInteractiveCustomCommand::TInteractiveCustomCommand(TCustomCommand *childCustomCommand)
    : FChildCustomCommand(childCustomCommand) {}

int TInteractiveCustomCommand::PatternLen(const UnicodeString &command, int index) {
  DebugUsedParam2(command, index);
  return 2;
}

bool TInteractiveCustomCommand::PatternReplacement(int index, const UnicodeString &pattern,
                                                   UnicodeString &replacement, bool &delimit) {
  DebugUsedParam(index);
  delimit = false;
  if (FChildCustomCommand != nullptr && FChildCustomCommand->HasAnyPatterns(pattern)) {
    replacement = FChildCustomCommand->Complete(pattern, true);
    return true;
  }
  replacement = pattern;
  return true;
}

void TInteractiveCustomCommand::Prompt(int index, const UnicodeString &prompt, UnicodeString &value) {
  DebugUsedParam2(index, prompt);
  value = UnicodeString();
}

void TInteractiveCustomCommand::Execute(const UnicodeString &command, UnicodeString &value) {
  DebugUsedParam(command);
  value = UnicodeString();
}

} // namespace linscp
