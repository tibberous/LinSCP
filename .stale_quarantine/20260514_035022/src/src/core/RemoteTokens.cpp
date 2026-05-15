// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/RemoteTokens.h"

namespace linscp {

TRemoteToken::TRemoteToken() : FID(0), FIDValid(false) {}
TRemoteToken::TRemoteToken(const UnicodeString &Name) : FName(Name), FID(0), FIDValid(false) {}
TRemoteToken::TRemoteToken(const TRemoteToken &rht) : FName(rht.FName), FID(rht.FID), FIDValid(rht.FIDValid) {}

void TRemoteToken::Clear() {
  FID = 0;
  FIDValid = false;
}

bool TRemoteToken::operator==(const TRemoteToken &rht) const {
  return (FName == rht.FName) && (FIDValid == rht.FIDValid) && (!FIDValid || (FID == rht.FID));
}

bool TRemoteToken::operator!=(const TRemoteToken &rht) const { return !(*this == rht); }

TRemoteToken &TRemoteToken::operator=(const TRemoteToken &rht) {
  if (this != &rht) {
    FName = rht.FName;
    FIDValid = rht.FIDValid;
    FID = rht.FID;
  }
  return *this;
}

int TRemoteToken::Compare(const TRemoteToken &rht) const {
  if (!FName.IsEmpty()) {
    return !rht.FName.IsEmpty() ? FName.CompareIC(rht.FName) : -1;
  }
  if (!rht.FName.IsEmpty()) {
    return 1;
  }
  if (FIDValid) {
    return rht.FIDValid ? CompareValue(FID, rht.FID) : -1;
  }
  return rht.FIDValid ? 1 : 0;
}

void TRemoteToken::SetID(unsigned int value) {
  FID = value;
  FIDValid = true;
}

bool TRemoteToken::NameValid() const { return !FName.IsEmpty(); }
bool TRemoteToken::IsSet() const { return !FName.IsEmpty() || FIDValid; }

UnicodeString TRemoteToken::DisplayText() const {
  if (!FName.IsEmpty()) {
    return FName;
  }
  if (FIDValid) {
    return IntToStr(static_cast<int>(FID));
  }
  return UnicodeString();
}

UnicodeString TRemoteToken::LogText() const {
  return UnicodeString(L"\"") + FName + L"\" [" + IntToStr(static_cast<int>(FID)) + L"]";
}

std::unique_ptr<TRemoteTokenList> TRemoteTokenList::Duplicate() const {
  auto result = std::make_unique<TRemoteTokenList>();
  for (const auto &token : FTokens) {
    result->Add(token);
  }
  return result;
}

void TRemoteTokenList::Clear() {
  FTokens.clear();
  FNameMap.clear();
  FIDMap.clear();
}

void TRemoteTokenList::Add(const TRemoteToken &Token) {
  FTokens.push_back(Token);
  const size_t index = FTokens.size() - 1;
  if (Token.IDValid()) {
    FIDMap.insert(TIDMap::value_type(Token.ID(), index));
  }
  if (Token.NameValid()) {
    FNameMap.insert(TNameMap::value_type(Token.Name(), index));
  }
}

void TRemoteTokenList::AddUnique(const TRemoteToken &Token) {
  if (Token.IDValid()) {
    if (FIDMap.find(Token.ID()) == FIDMap.end()) {
      Add(Token);
    }
  } else if (Token.NameValid()) {
    if (FNameMap.find(Token.Name()) == FNameMap.end()) {
      Add(Token);
    }
  }
}

bool TRemoteTokenList::Exists(const UnicodeString &Name) const {
  return FNameMap.find(Name) != FNameMap.end();
}

const TRemoteToken *TRemoteTokenList::Find(unsigned int ID) const {
  auto it = FIDMap.find(ID);
  return it != FIDMap.end() ? &FTokens[it->second] : nullptr;
}

const TRemoteToken *TRemoteTokenList::Find(const UnicodeString &Name) const {
  auto it = FNameMap.find(Name);
  return it != FNameMap.end() ? &FTokens[it->second] : nullptr;
}

void TRemoteTokenList::Log(TTerminal *Terminal, const wchar_t *Title) {
  if (Terminal == nullptr) {
    return;
  }
  if (!FTokens.empty()) {
    Terminal->LogEvent(UnicodeString(L"Following ") + UnicodeString(Title) + L" found:");
    for (const auto &token : FTokens) {
      Terminal->LogEvent(UnicodeString(L"  ") + token.LogText());
    }
  } else {
    Terminal->LogEvent(UnicodeString(L"No ") + UnicodeString(Title) + L" found.");
  }
}

int TRemoteTokenList::Count() const { return static_cast<int>(FTokens.size()); }

const TRemoteToken *TRemoteTokenList::Token(int Index) const {
  return &FTokens.at(static_cast<size_t>(Index));
}

} // namespace linscp
