#pragma once

#include "linscp/Compat.h"

namespace linscp {

class TRights {
public:
  static const int TextLen = 9;
  static const wchar_t UndefSymbol = L'$';
  static const wchar_t UnsetSymbol = L'-';
  static const wchar_t UnsetSymbolWin = L'*';
  static const wchar_t BasicSymbols[];
  static const wchar_t CombinedSymbols[];
  static const wchar_t ExtendedSymbols[];
  static const wchar_t ModeGroups[];

  enum TRightLevel {
    rlNone = -1,
    rlRead,
    rlWrite,
    rlExec,
    rlSpecial,
    rlFirst = rlRead,
    rlLastNormal = rlExec,
    rlLastWithSpecial = rlSpecial,
    rlS3Read = rlRead,
    rlS3Write = rlWrite,
    rlS3ReadACP = rlExec,
    rlS3WriteACP = rlSpecial,
    rlLastAcl = rlLastWithSpecial,
  };

  enum TRightGroup {
    rgUser,
    rgGroup,
    rgOther,
    rgFirst = rgUser,
    rgLast = rgOther,
    rgS3AllAwsUsers = rgGroup,
    rgS3AllUsers = rgOther,
  };

  enum TRight {
    rrUserIDExec,
    rrGroupIDExec,
    rrStickyBit,
    rrUserRead,
    rrUserWrite,
    rrUserExec,
    rrGroupRead,
    rrGroupWrite,
    rrGroupExec,
    rrOtherRead,
    rrOtherWrite,
    rrOtherExec,
    rrFirst = rrUserIDExec,
    rrLast = rrOtherExec
  };

  enum TFlag {
    rfSetUID = 04000,
    rfSetGID = 02000,
    rfStickyBit = 01000,
    rfUserRead = 00400,
    rfUserWrite = 00200,
    rfUserExec = 00100,
    rfGroupRead = 00040,
    rfGroupWrite = 00020,
    rfGroupExec = 00010,
    rfOtherRead = 00004,
    rfOtherWrite = 00002,
    rfOtherExec = 00001,
    rfRead = 00444,
    rfWrite = 00222,
    rfExec = 00111,
    rfNo = 00000,
    rfDefault = 00644,
    rfAll = 00777,
    rfSpecials = 07000,
    rfAllSpecials = 07777,
    rfS3Read = rfOtherRead,
    rfS3Write = rfOtherWrite,
    rfS3ReadACP = rfOtherExec,
    rfS3WriteACP = rfStickyBit,
  };

  enum TUnsupportedFlag { rfDirectory = 040000 };
  enum TState { rsNo, rsYes, rsUndef };

  static TFlag RightToFlag(TRight Right);
  static TRight CalculateRight(TRightGroup Group, TRightLevel Level);
  static TFlag CalculateFlag(TRightGroup Group, TRightLevel Level);
  static unsigned short CalculatePermissions(TRightGroup Group, TRightLevel Level,
                                             TRightLevel Level2 = rlNone,
                                             TRightLevel Level3 = rlNone);

  TRights();
  explicit TRights(unsigned short Number);
  TRights(const TRights &Source);

  void Assign(const TRights *Source);
  void AddExecute();
  void AllUndef();
  TRights Combine(const TRights &Other) const;
  void SetTextOverride(const UnicodeString &value);

  bool operator==(const TRights &rhr) const;
  bool operator==(unsigned short rhr) const;
  bool operator!=(const TRights &rhr) const;
  TRights &operator=(const TRights &rhr);
  TRights &operator=(unsigned short rhr);
  TRights operator~() const;
  TRights operator&(unsigned short rhr) const;
  TRights operator&(const TRights &rhr) const;
  TRights &operator&=(unsigned short rhr);
  TRights &operator&=(const TRights &rhr);
  TRights operator|(unsigned short rhr) const;
  TRights operator|(const TRights &rhr) const;
  TRights &operator|=(unsigned short rhr);
  TRights &operator|=(const TRights &rhr);
  operator unsigned short() const;
  operator unsigned long() const;

  UnicodeString GetChmodStr(int Directory) const;

  bool AllowUndef() const { return FAllowUndef; }
  void SetAllowUndef(bool value);
  bool IsUndef() const;
  UnicodeString ModeStr() const;
  UnicodeString Octal() const;
  void SetOctal(UnicodeString value);
  unsigned short Number() const;
  void SetNumber(unsigned short value);
  unsigned short NumberSet() const { return FSet; }
  unsigned short NumberUnset() const { return FUnset; }
  unsigned long NumberDecadic() const;
  bool ReadOnly() const;
  void SetReadOnly(bool value);
  bool Right(TRight Right) const;
  void SetRight(TRight Right, bool value);
  TState RightUndef(TRight Right) const;
  void SetRightUndef(TRight Right, TState value);
  UnicodeString Text() const;
  void SetText(const UnicodeString &value);
  bool Unknown() const { return FUnknown; }

private:
  bool FAllowUndef = false;
  unsigned short FSet = 0;
  unsigned short FUnset = 0;
  UnicodeString FText;
  bool FUnknown = true;
};

} // namespace linscp
