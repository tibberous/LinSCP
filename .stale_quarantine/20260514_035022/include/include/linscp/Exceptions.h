#pragma once

#include "linscp/Compat.h"

#include <memory>
#include <set>
#include <typeinfo>

namespace linscp {

bool ShouldDisplayException(Exception *E);
bool ExceptionMessage(Exception *E, UnicodeString &Message);
bool ExceptionMessageFormatted(Exception *E, UnicodeString &Message);
bool ExceptionFullMessage(Exception *E, UnicodeString &Message);
UnicodeString SysErrorMessageForError(int LastError);
UnicodeString LastSysErrorMessage();
TStrings *ExceptionToMoreMessages(Exception *E);
bool IsInternalException(Exception *E);

enum TOnceDoneOperation { odoIdle, odoDisconnect, odoSuspend, odoShutDown };

#define LINSCP_WIDEN2(x) L##x
#define LINSCP_WIDEN(x) LINSCP_WIDEN2(x)

#define LINSCP_EXCEPTION_CLASS(NAME, BASE)                                    \
class NAME : public BASE {                                                     \
public:                                                                        \
  explicit NAME(const UnicodeString &message = UnicodeString()) : BASE(message) {} \
  explicit NAME(const char *message) : BASE(message) {}                       \
  NAME(Exception *E, UnicodeString Msg = UnicodeString(), UnicodeString HelpKeyword = UnicodeString()) \
      : BASE(E, Msg, HelpKeyword) {}                                           \
  UnicodeString ClassName() const override { return LINSCP_WIDEN(#NAME); }                 \
  ExtException *Clone() override;                                              \
  void Rethrow() override;                                                     \
};

class EAbort : public Exception {
public:
  explicit EAbort(const UnicodeString &message = L"") : Exception(message) {}
  UnicodeString ClassName() const override { return L"EAbort"; }
};

class EExternal : public Exception {
public:
  explicit EExternal(const UnicodeString &message = L"") : Exception(message) {}
  UnicodeString ClassName() const override { return L"EExternal"; }
};

class EAccessViolation : public EExternal {
public:
  explicit EAccessViolation(const UnicodeString &message = L"") : EExternal(message) {}
  UnicodeString ClassName() const override { return L"EAccessViolation"; }
};

class EIntError : public EExternal {
public:
  explicit EIntError(const UnicodeString &message = L"") : EExternal(message) {}
  UnicodeString ClassName() const override { return L"EIntError"; }
};

class EMathError : public EExternal {
public:
  explicit EMathError(const UnicodeString &message = L"") : EExternal(message) {}
  UnicodeString ClassName() const override { return L"EMathError"; }
};

class EHeapException : public EExternal {
public:
  explicit EHeapException(const UnicodeString &message = L"") : EExternal(message) {}
  UnicodeString ClassName() const override { return L"EHeapException"; }
};

class EListError : public Exception {
public:
  explicit EListError(const UnicodeString &message = L"") : Exception(message) {}
  UnicodeString ClassName() const override { return L"EListError"; }
};

class EStringListError : public EListError {
public:
  explicit EStringListError(const UnicodeString &message = L"") : EListError(message) {}
  UnicodeString ClassName() const override { return L"EStringListError"; }
};

class EVariantError : public Exception {
public:
  explicit EVariantError(const UnicodeString &message = L"") : Exception(message) {}
  UnicodeString ClassName() const override { return L"EVariantError"; }
};

class EInvalidOperation : public Exception {
public:
  explicit EInvalidOperation(const UnicodeString &message = L"") : Exception(message) {}
  UnicodeString ClassName() const override { return L"EInvalidOperation"; }
};

class EFilerError : public Exception {
public:
  explicit EFilerError(const UnicodeString &message = L"") : Exception(message) {}
  UnicodeString ClassName() const override { return L"EFilerError"; }
};

class ExtException : public Exception {
public:
  explicit ExtException(const UnicodeString &Msg = UnicodeString());
  ExtException(Exception *E);
  ExtException(Exception *E, UnicodeString Msg, UnicodeString HelpKeyword = UnicodeString());
  ExtException(UnicodeString Msg, Exception *E, UnicodeString HelpKeyword = UnicodeString());
  ExtException(UnicodeString Msg, UnicodeString MoreMessages, UnicodeString HelpKeyword = UnicodeString());
  ExtException(UnicodeString Msg, TStrings *MoreMessages, bool Own, UnicodeString HelpKeyword = UnicodeString());
  ~ExtException() override;

  TStrings *MoreMessages() const { return FMoreMessages.get(); }
  UnicodeString HelpKeyword() const { return FHelpKeyword; }
  UnicodeString ClassName() const override { return L"ExtException"; }

  static ExtException *CloneFrom(Exception *E);
  virtual ExtException *Clone();
  virtual void Rethrow();

protected:
  void AddMoreMessages(Exception *E);

private:
  std::unique_ptr<TStrings> FMoreMessages;
  UnicodeString FHelpKeyword;
};

LINSCP_EXCEPTION_CLASS(ESsh, ExtException)
LINSCP_EXCEPTION_CLASS(ETerminal, ExtException)
LINSCP_EXCEPTION_CLASS(ECommand, ExtException)
LINSCP_EXCEPTION_CLASS(EScp, ExtException)

class ESkipFile : public ExtException {
public:
  ESkipFile() : ExtException(UnicodeString()) {}
  ESkipFile(Exception *E, UnicodeString Msg = UnicodeString(), UnicodeString HelpKeyword = UnicodeString())
      : ExtException(E, Msg, HelpKeyword) {}
  UnicodeString ClassName() const override { return L"ESkipFile"; }
  ExtException *Clone() override;
  void Rethrow() override;
};

class EOSExtException : public ExtException {
public:
  EOSExtException();
  explicit EOSExtException(UnicodeString Msg);
  EOSExtException(UnicodeString Msg, int LastError);
  UnicodeString ClassName() const override { return L"EOSExtException"; }
  ExtException *Clone() override;
  void Rethrow() override;
};

class ECRTExtException : public EOSExtException {
public:
  ECRTExtException();
  explicit ECRTExtException(UnicodeString Msg);
  UnicodeString ClassName() const override { return L"ECRTExtException"; }
  ExtException *Clone() override;
  void Rethrow() override;
};

class EFatal : public ExtException {
public:
  EFatal(Exception *E, UnicodeString Msg, UnicodeString HelpKeyword = UnicodeString());
  bool ReopenQueried() const { return FReopenQueried; }
  void SetReopenQueried(bool value) { FReopenQueried = value; }
  UnicodeString ClassName() const override { return L"EFatal"; }
  ExtException *Clone() override;
  void Rethrow() override;

private:
  bool FReopenQueried = false;
};

class ESshFatal : public EFatal {
public:
  ESshFatal(Exception *E, UnicodeString Msg = UnicodeString(), UnicodeString HelpKeyword = UnicodeString())
      : EFatal(E, Msg, HelpKeyword) {}
  UnicodeString ClassName() const override { return L"ESshFatal"; }
  ExtException *Clone() override;
  void Rethrow() override;
};

class ESshTerminate : public EFatal {
public:
  ESshTerminate(Exception *E, UnicodeString Msg, TOnceDoneOperation AOperation,
                const UnicodeString &ATargetLocalPath, const UnicodeString &ADestLocalFileName);

  UnicodeString ClassName() const override { return L"ESshTerminate"; }
  ExtException *Clone() override;
  void Rethrow() override;

  TOnceDoneOperation Operation;
  UnicodeString TargetLocalPath;
  UnicodeString DestLocalFileName;
};

class ECallbackGuardAbort : public EAbort {
public:
  ECallbackGuardAbort();
  UnicodeString ClassName() const override { return L"ECallbackGuardAbort"; }
};

void IgnoreException(const std::type_info &ExceptionType);
Exception *CloneException(Exception *ExceptionValue);
void RethrowException(Exception *E);
UnicodeString GetExceptionHelpKeyword(Exception *E);
UnicodeString MergeHelpKeyword(const UnicodeString &PrimaryHelpKeyword, const UnicodeString &SecondaryHelpKeyword);
bool IsInternalErrorHelpKeyword(const UnicodeString &HelpKeyword);
UnicodeString AddContextToExceptionMessage(const Exception &E, const UnicodeString &NewContext);

} // namespace linscp
