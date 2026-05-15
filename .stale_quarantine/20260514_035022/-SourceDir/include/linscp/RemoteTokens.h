#pragma once

#include "linscp/Compat.h"
#include "linscp/TerminalFwd.h"

#include <map>
#include <memory>
#include <vector>

namespace linscp {

const UnicodeString PartialExt(L".filepart");
const UnicodeString SymlinkStr(L" -> ");
const UnicodeString RootDirectory(L"/");
constexpr wchar_t FileTypeDefault = L'-';
constexpr wchar_t FileTypeSymlink = L'L';
constexpr wchar_t FileTypeDirectory = L'D';

class TRemoteToken {
public:
  TRemoteToken();
  explicit TRemoteToken(const UnicodeString &Name);
  TRemoteToken(const TRemoteToken &rht);

  void Clear();

  bool operator==(const TRemoteToken &rht) const;
  bool operator!=(const TRemoteToken &rht) const;
  TRemoteToken &operator=(const TRemoteToken &rht);

  int Compare(const TRemoteToken &rht) const;

  const UnicodeString &Name() const { return FName; }
  void SetName(const UnicodeString &value) { FName = value; }
  bool NameValid() const;
  unsigned int ID() const { return FID; }
  void SetID(unsigned int value);
  bool IDValid() const { return FIDValid; }
  bool IsSet() const;
  UnicodeString LogText() const;
  UnicodeString DisplayText() const;

private:
  UnicodeString FName;
  unsigned int FID;
  bool FIDValid;
};

class TRemoteTokenList {
public:
  std::unique_ptr<TRemoteTokenList> Duplicate() const;
  void Clear();
  void Add(const TRemoteToken &Token);
  void AddUnique(const TRemoteToken &Token);
  bool Exists(const UnicodeString &Name) const;
  const TRemoteToken *Find(unsigned int ID) const;
  const TRemoteToken *Find(const UnicodeString &Name) const;
  void Log(TTerminal *Terminal, const wchar_t *Title);

  int Count() const;
  const TRemoteToken *Token(int Index) const;

private:
  using TTokens = std::vector<TRemoteToken>;
  using TNameMap = std::map<UnicodeString, size_t>;
  using TIDMap = std::map<unsigned int, size_t>;

  TTokens FTokens;
  TNameMap FNameMap;
  TIDMap FIDMap;
};

} // namespace linscp
