#pragma once

#include "linscp/Compat.h"
#include "linscp/Exceptions.h"

#include <vector>

namespace linscp {

class EFileMasksException : public Exception {
public:
  EFileMasksException(UnicodeString message, int errorStart, int errorLen);
  UnicodeString ClassName() const override { return L"EFileMasksException"; }
  int ErrorStart = 0;
  int ErrorLen = 0;
};

extern const wchar_t IncludeExcludeFileMasksDelimiter;
#define MASK_INDEX(DIRECTORY, INCLUDE) (((DIRECTORY) ? 2 : 0) + ((INCLUDE) ? 0 : 1))

class TFileMasks {
public:
  struct TParams {
    TParams();
    long long Size = -1;
    TDateTime Modification = 0;
    UnicodeString ToString() const;
  };

  static bool IsMask(const UnicodeString mask);
  static UnicodeString EscapeMask(const UnicodeString &text);
  static UnicodeString NormalizeMask(const UnicodeString &mask, const UnicodeString &anyMask = L"");
  static UnicodeString ComposeMaskStr(TStrings *includeFileMasksStr, TStrings *excludeFileMasksStr,
                                      TStrings *includeDirectoryMasksStr, TStrings *excludeDirectoryMasksStr);
  static UnicodeString ComposeMaskStr(TStrings *masksStr, bool directory);

  TFileMasks();
  explicit TFileMasks(int forceDirectoryMasks);
  TFileMasks(const TFileMasks &source);
  explicit TFileMasks(const UnicodeString &masks);
  ~TFileMasks();

  TFileMasks &operator=(const TFileMasks &source);
  TFileMasks &operator=(const UnicodeString &masks);
  bool operator==(const TFileMasks &other) const;
  bool operator==(const UnicodeString &text) const;

  void SetMask(const UnicodeString &mask);
  void SetMasks(const UnicodeString &value) { SetMask(value); }

  bool MatchesFileName(const UnicodeString &fileName, bool directory = false, const TParams *params = nullptr) const;
  bool Matches(const UnicodeString fileName, bool local, bool directory, const TParams *params = nullptr) const;
  bool Matches(const UnicodeString fileName, bool local, bool directory, const TParams *params,
               bool recurseInclude, bool &implicitMatch) const;

  void SetRoots(const UnicodeString &localRoot, const UnicodeString &remoteRoot);
  void SetRoots(TStrings *localFileList, const UnicodeString &remoteRoot);
  void SetRoots(const UnicodeString &localRoot, TStrings *remoteFileList);

  UnicodeString Masks() const { return FStr; }
  bool NoImplicitMatchWithDirExcludeMask() const { return FNoImplicitMatchWithDirExcludeMask; }
  void SetNoImplicitMatchWithDirExcludeMask(bool value) { FNoImplicitMatchWithDirExcludeMask = value; }
  bool AllDirsAreImplicitlyIncluded() const { return FAllDirsAreImplicitlyIncluded; }
  void SetAllDirsAreImplicitlyIncluded(bool value) { FAllDirsAreImplicitlyIncluded = value; }

  TStrings *GetMasksStr(int index) const;
  TStrings *IncludeFileMasksStr() const { return GetMasksStr(MASK_INDEX(false, true)); }
  TStrings *ExcludeFileMasksStr() const { return GetMasksStr(MASK_INDEX(false, false)); }
  TStrings *IncludeDirectoryMasksStr() const { return GetMasksStr(MASK_INDEX(true, true)); }
  TStrings *ExcludeDirectoryMasksStr() const { return GetMasksStr(MASK_INDEX(true, false)); }

private:
  struct ParsedMasks {
    std::vector<UnicodeString> includeFiles;
    std::vector<UnicodeString> excludeFiles;
    std::vector<UnicodeString> includeDirs;
    std::vector<UnicodeString> excludeDirs;
  };

  int FForceDirectoryMasks = 0;
  UnicodeString FStr;
  bool FNoImplicitMatchWithDirExcludeMask = false;
  bool FAllDirsAreImplicitlyIncluded = false;
  UnicodeString FLocalRoot;
  UnicodeString FRemoteRoot;
  mutable std::unique_ptr<TStringList> FMasksStr[4];
  ParsedMasks FParsed;

  void Parse();
  static std::vector<UnicodeString> SplitMaskList(const UnicodeString &text);
  static bool MaskMatches(const UnicodeString &mask, const UnicodeString &value);
  static bool MaskListMatches(const std::vector<UnicodeString> &masks, const UnicodeString &fileName, const UnicodeString &baseName);
  static UnicodeString BaseName(const UnicodeString &path);
  static bool LooksDirectoryMask(const UnicodeString &mask);
  static UnicodeString TrimDirectoryMarker(UnicodeString mask);
};

UnicodeString MaskFileName(UnicodeString fileName, const UnicodeString mask);
bool IsFileNameMask(const UnicodeString &mask);
bool IsEffectiveFileNameMask(const UnicodeString &mask);
UnicodeString DelimitFileNameMask(UnicodeString mask);

class TCustomCommand {
public:
  TCustomCommand() = default;
  virtual ~TCustomCommand() = default;
  UnicodeString Complete(const UnicodeString &command, bool lastPass);
  virtual void Validate(const UnicodeString &command);
  bool HasAnyPatterns(const UnicodeString &command);
  static UnicodeString Escape(const UnicodeString &text);

protected:
  static const wchar_t NoQuote;
  static const UnicodeString Quotes;
  virtual int PatternLen(const UnicodeString &command, int index) = 0;
  virtual bool PatternReplacement(int index, const UnicodeString &pattern, UnicodeString &replacement, bool &delimit) = 0;
  virtual void DelimitReplacement(UnicodeString &replacement, wchar_t quote);
};

class TInteractiveCustomCommand : public TCustomCommand {
public:
  explicit TInteractiveCustomCommand(TCustomCommand *childCustomCommand);

protected:
  int PatternLen(const UnicodeString &command, int index) override;
  bool PatternReplacement(int index, const UnicodeString &pattern, UnicodeString &replacement, bool &delimit) override;
  virtual void Prompt(int index, const UnicodeString &prompt, UnicodeString &value);
  virtual void Execute(const UnicodeString &command, UnicodeString &value);

private:
  TCustomCommand *FChildCustomCommand = nullptr;
};

} // namespace linscp
