// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/RemoteRights.h"

#include <array>

namespace linscp {

const wchar_t TRights::BasicSymbols[] = L"rwxrwxrwx";
const wchar_t TRights::CombinedSymbols[] = L"--s--s--t";
const wchar_t TRights::ExtendedSymbols[] = L"--S--S--T";
const wchar_t TRights::ModeGroups[] = L"ugo";

TRights::TRights() { SetNumber(0); FUnknown = true; }

TRights::TRights(unsigned short ANumber) { SetNumber(ANumber); }

TRights::TRights(const TRights &Source) { Assign(&Source); }

void TRights::Assign(const TRights *Source) {
  if (Source == nullptr) {
    SetNumber(0);
    FUnknown = true;
    return;
  }
  FAllowUndef = Source->FAllowUndef;
  FSet = Source->FSet;
  FUnset = Source->FUnset;
  FText = Source->FText;
  FUnknown = Source->FUnknown;
}

TRights::TRight TRights::CalculateRight(TRightGroup Group, TRightLevel Level) {
  int result = 0;
  if (Level == rlSpecial) {
    result = rrUserIDExec + Group;
  } else {
    DebugAssert(rlRead == 0);
    result = rrUserRead + Level + (Group * 3);
  }
  return static_cast<TRight>(result);
}

TRights::TFlag TRights::RightToFlag(TRights::TRight Right) {
  return static_cast<TFlag>(1 << (rrLast - Right));
}

TRights::TFlag TRights::CalculateFlag(TRightGroup Group, TRightLevel Level) {
  return RightToFlag(CalculateRight(Group, Level));
}

unsigned short TRights::CalculatePermissions(TRightGroup Group, TRightLevel Level, TRightLevel Level2, TRightLevel Level3) {
  unsigned int permissions = static_cast<unsigned int>(CalculateFlag(Group, Level));
  if (Level2 != rlNone) {
    permissions |= static_cast<unsigned int>(CalculateFlag(Group, Level2));
  }
  if (Level3 != rlNone) {
    permissions |= static_cast<unsigned int>(CalculateFlag(Group, Level3));
  }
  return static_cast<unsigned short>(permissions);
}

bool TRights::operator==(const TRights &rhr) const {
  if (AllowUndef() || rhr.AllowUndef()) {
    for (int right = rrFirst; right <= rrLast; ++right) {
      if (RightUndef(static_cast<TRight>(right)) != rhr.RightUndef(static_cast<TRight>(right))) {
        return false;
      }
    }
    return true;
  }
  return Number() == rhr.Number();
}

bool TRights::operator==(unsigned short rhr) const { return Number() == rhr; }
bool TRights::operator!=(const TRights &rhr) const { return !(*this == rhr); }

TRights &TRights::operator=(unsigned short rhr) {
  SetNumber(rhr);
  return *this;
}

TRights &TRights::operator=(const TRights &rhr) {
  Assign(&rhr);
  return *this;
}

TRights TRights::operator~() const { return TRights(static_cast<unsigned short>(~Number())); }

TRights TRights::operator&(const TRights &rhr) const {
  TRights result(*this);
  result &= rhr;
  return result;
}

TRights TRights::operator&(unsigned short rhr) const {
  TRights result(*this);
  result &= rhr;
  return result;
}

TRights &TRights::operator&=(const TRights &rhr) {
  if (AllowUndef() || rhr.AllowUndef()) {
    for (int right = rrFirst; right <= rrLast; ++right) {
      const auto r = static_cast<TRight>(right);
      if (RightUndef(r) != rhr.RightUndef(r)) {
        SetRightUndef(r, rsNo);
      }
    }
  } else {
    SetNumber(static_cast<unsigned short>(Number() & rhr.Number()));
  }
  return *this;
}

TRights &TRights::operator&=(unsigned short rhr) {
  SetNumber(static_cast<unsigned short>(Number() & rhr));
  return *this;
}

TRights TRights::operator|(const TRights &rhr) const {
  TRights result(*this);
  result |= rhr;
  return result;
}

TRights TRights::operator|(unsigned short rhr) const {
  TRights result(*this);
  result |= rhr;
  return result;
}

TRights &TRights::operator|=(const TRights &rhr) {
  if (AllowUndef() || rhr.AllowUndef()) {
    SetAllowUndef(true);
    for (int right = rrFirst; right <= rrLast; ++right) {
      const auto r = static_cast<TRight>(right);
      const TState left = RightUndef(r);
      const TState other = rhr.RightUndef(r);
      if (left == rsYes || other == rsYes) {
        SetRightUndef(r, rsYes);
      } else if (left == rsUndef || other == rsUndef) {
        SetRightUndef(r, rsUndef);
      } else {
        SetRightUndef(r, rsNo);
      }
    }
  } else {
    SetNumber(static_cast<unsigned short>(Number() | rhr.Number()));
  }
  return *this;
}

TRights &TRights::operator|=(unsigned short rhr) {
  SetNumber(static_cast<unsigned short>(Number() | rhr));
  return *this;
}

void TRights::SetAllowUndef(bool value) {
  if (FAllowUndef == value) {
    return;
  }
  FAllowUndef = value;
  if (!FAllowUndef && IsUndef()) {
    SetNumber(FSet);
  }
}

void TRights::SetText(const UnicodeString &value) {
  FSet = 0;
  FUnset = 0;
  FText = L"";

  if (value.IsEmpty()) {
    FUnknown = true;
    return;
  }

  if (value.Length() != TextLen) {
    FText = value;
    FUnknown = false;
    return;
  }

  bool keepText = false;
  int flag = 00001;
  int extendedFlag = 01000;
  for (int i = TextLen; i >= 1; --i) {
    const wchar_t ch = value[i];
    const bool extendedPos = ((i % 3) == 0);

    if (ch == UndefSymbol) {
      if (!FAllowUndef) {
        keepText = true;
      }
    } else if (ch == UnsetSymbol || ch == UnsetSymbolWin) {
      FUnset |= static_cast<unsigned short>(flag);
      if (extendedPos) {
        FUnset |= static_cast<unsigned short>(extendedFlag);
      }
    } else if (extendedPos && ch == CombinedSymbols[i - 1]) {
      FSet |= static_cast<unsigned short>(flag | extendedFlag);
    } else if (extendedPos && ch == ExtendedSymbols[i - 1]) {
      FSet |= static_cast<unsigned short>(extendedFlag);
      FUnset |= static_cast<unsigned short>(flag);
    } else if (ch == BasicSymbols[i - 1]) {
      FSet |= static_cast<unsigned short>(flag);
      if (extendedPos) {
        FUnset |= static_cast<unsigned short>(extendedFlag);
      }
    } else {
      keepText = true;
    }

    flag <<= 1;
    if (i % 3 == 1) {
      extendedFlag <<= 1;
    }
  }

  FText = keepText ? value : UnicodeString();
  FUnknown = false;
}

void TRights::SetTextOverride(const UnicodeString &value) {
  if (FText != value) {
    FText = value;
    FUnknown = false;
  }
}

UnicodeString TRights::Text() const {
  if (!FText.IsEmpty()) {
    return FText;
  }

  UnicodeString result;
  result.SetLength(TextLen);
  int flag = 00001;
  int extendedFlag = 01000;
  int i = TextLen;
  bool extendedPos = true;
  while (i >= 1) {
    wchar_t symbol = UndefSymbol;
    if (extendedPos && ((FSet & (flag | extendedFlag)) == (flag | extendedFlag))) {
      symbol = CombinedSymbols[i - 1];
    } else if ((FSet & flag) != 0) {
      symbol = BasicSymbols[i - 1];
    } else if (extendedPos && ((FSet & extendedFlag) != 0)) {
      symbol = ExtendedSymbols[i - 1];
    } else if ((!extendedPos && ((FUnset & flag) == flag)) ||
               (extendedPos && ((FUnset & (flag | extendedFlag)) == (flag | extendedFlag)))) {
      symbol = UnsetSymbol;
    }
    result[i] = symbol;
    flag <<= 1;
    --i;
    extendedPos = ((i % 3) == 0);
    if (extendedPos) {
      extendedFlag <<= 1;
    }
  }
  return result;
}

void TRights::SetOctal(UnicodeString value) {
  UnicodeString octal(value);
  if (octal.Length() == 3) {
    octal = L"0" + octal;
  }
  bool correct = (octal.Length() == 4);
  for (int i = 1; i <= octal.Length() && correct; ++i) {
    correct = (octal[i] >= L'0') && (octal[i] <= L'7');
  }
  if (!correct) {
    throw Exception(L"Invalid octal permissions: " + value);
  }
  SetNumber(static_cast<unsigned short>(((octal[1] - L'0') << 9) +
                                        ((octal[2] - L'0') << 6) +
                                        ((octal[3] - L'0') << 3) +
                                        ((octal[4] - L'0') << 0)));
  FText = L"";
  FUnknown = false;
}

unsigned long TRights::NumberDecadic() const {
  unsigned long n = NumberSet();
  return ((n & 07000) / 01000 * 1000) +
         ((n & 00700) / 0100 * 100) +
         ((n & 00070) / 0010 * 10) +
         ((n & 00007) / 0001 * 1);
}

UnicodeString TRights::Octal() const {
  unsigned short n = NumberSet();
  UnicodeString result;
  result.SetLength(4);
  result[1] = static_cast<wchar_t>(L'0' + ((n & 07000) >> 9));
  result[2] = static_cast<wchar_t>(L'0' + ((n & 00700) >> 6));
  result[3] = static_cast<wchar_t>(L'0' + ((n & 00070) >> 3));
  result[4] = static_cast<wchar_t>(L'0' + ((n & 00007) >> 0));
  return result;
}

void TRights::SetNumber(unsigned short value) {
  if ((FSet != value) || ((FSet | FUnset) != rfAllSpecials)) {
    FSet = value;
    FUnset = static_cast<unsigned short>(rfAllSpecials & ~FSet);
    FText = L"";
  }
  FUnknown = false;
}

unsigned short TRights::Number() const {
  DebugAssert(!IsUndef());
  return FSet;
}

void TRights::SetRight(TRight Right, bool value) { SetRightUndef(Right, value ? rsYes : rsNo); }

bool TRights::Right(TRight Right) const {
  const TState state = RightUndef(Right);
  DebugAssert(state != rsUndef);
  return state == rsYes;
}

void TRights::SetRightUndef(TRight Right, TState value) {
  if (value == RightUndef(Right)) {
    return;
  }
  DebugAssert((value != rsUndef) || AllowUndef());
  const TFlag flag = RightToFlag(Right);
  switch (value) {
    case rsYes:
      FSet |= static_cast<unsigned short>(flag);
      FUnset &= static_cast<unsigned short>(~flag);
      break;
    case rsNo:
      FSet &= static_cast<unsigned short>(~flag);
      FUnset |= static_cast<unsigned short>(flag);
      break;
    case rsUndef:
    default:
      FSet &= static_cast<unsigned short>(~flag);
      FUnset &= static_cast<unsigned short>(~flag);
      break;
  }
  FText = L"";
  FUnknown = false;
}

TRights::TState TRights::RightUndef(TRight Right) const {
  const TFlag flag = RightToFlag(Right);
  if ((FSet & flag) != 0) {
    return rsYes;
  }
  if ((FUnset & flag) != 0) {
    return rsNo;
  }
  return rsUndef;
}

void TRights::SetReadOnly(bool value) {
  SetRight(rrUserWrite, !value);
  SetRight(rrGroupWrite, !value);
  SetRight(rrOtherWrite, !value);
}

bool TRights::ReadOnly() const {
  return !Right(rrUserWrite) && !Right(rrGroupWrite) && !Right(rrOtherWrite);
}

UnicodeString TRights::GetChmodStr(int Directory) const {
  if (IsUndef()) {
    return ModeStr();
  }
  UnicodeString result = Octal();
  if (Directory != 0) {
    result = L"0" + result;
  }
  return result;
}

UnicodeString TRights::ModeStr() const {
  UnicodeString result;
  for (int group = 0; group < 3; ++group) {
    UnicodeString setMode;
    UnicodeString unsetMode;
    for (int mode = 0; mode < 3; ++mode) {
      const int index = (group * 3) + mode;
      const auto right = static_cast<TRight>(rrUserRead + index);
      switch (RightUndef(right)) {
        case rsYes:
          setMode += BasicSymbols[index];
          break;
        case rsNo:
          unsetMode += BasicSymbols[index];
          break;
        case rsUndef:
          break;
      }
    }

    const auto specialRight = static_cast<TRight>(rrUserIDExec + group);
    const int specialIndex = (group * 3) + 2;
    switch (RightUndef(specialRight)) {
      case rsYes:
        setMode += CombinedSymbols[specialIndex];
        break;
      case rsNo:
        unsetMode += CombinedSymbols[specialIndex];
        break;
      case rsUndef:
        break;
    }

    if (!setMode.IsEmpty() || !unsetMode.IsEmpty()) {
      if (!result.IsEmpty()) {
        result += L',';
      }
      result += ModeGroups[group];
      if (!setMode.IsEmpty()) {
        result += L"+" + setMode;
      }
      if (!unsetMode.IsEmpty()) {
        result += L"-" + unsetMode;
      }
    }
  }
  return result;
}

void TRights::AddExecute() {
  for (int group = 0; group < 3; ++group) {
    const auto read = static_cast<TRight>(rrUserRead + (group * 3));
    const auto write = static_cast<TRight>(rrUserWrite + (group * 3));
    const auto exec = static_cast<TRight>(rrUserExec + (group * 3));
    if (RightUndef(read) == rsYes || RightUndef(write) == rsYes) {
      SetRight(exec, true);
    }
  }
  FUnknown = false;
}

void TRights::AllUndef() {
  FSet = 0;
  FUnset = 0;
  FText = L"";
  FUnknown = false;
}

bool TRights::IsUndef() const { return ((FSet | FUnset) != rfAllSpecials); }

TRights::operator unsigned short() const { return Number(); }
TRights::operator unsigned long() const { return Number(); }

TRights TRights::Combine(const TRights &Other) const {
  TRights result(*this);
  result |= Other.NumberSet();
  result &= static_cast<unsigned short>(~Other.NumberUnset());
  return result;
}

} // namespace linscp
