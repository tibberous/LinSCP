// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Exceptions.h"
#include "linscp/Usage.h"

#include <cerrno>
#include <cstring>

namespace linscp {

namespace {
std::set<UnicodeString> &IgnoredExceptionClassNames() {
  static std::set<UnicodeString> names;
  return names;
}

UnicodeString NormalizeClassName(const UnicodeString &ClassName) {
  std::wstring out = ClassName.str();
  std::replace(out.begin(), out.end(), L'.', L':');
  return UnicodeString(out).LowerCase();
}

bool IsIgnored(Exception *E) {
  if (E == nullptr) {
    return false;
  }
  return IgnoredExceptionClassNames().find(NormalizeClassName(E->QualifiedClassName())) != IgnoredExceptionClassNames().end();
}

bool IsInternalClass(Exception *E) {
  return dynamic_cast<EAccessViolation *>(E) != nullptr ||
         dynamic_cast<EListError *>(E) != nullptr ||
         dynamic_cast<EStringListError *>(E) != nullptr ||
         dynamic_cast<EIntError *>(E) != nullptr ||
         dynamic_cast<EMathError *>(E) != nullptr ||
         dynamic_cast<EVariantError *>(E) != nullptr ||
         dynamic_cast<EInvalidOperation *>(E) != nullptr ||
         dynamic_cast<EFilerError *>(E) != nullptr ||
         dynamic_cast<EExternal *>(E) != nullptr ||
         dynamic_cast<EHeapException *>(E) != nullptr;
}

UnicodeString MessageWithContext(const UnicodeString &Context, const UnicodeString &Message) {
  if (Context.IsEmpty()) {
    return Message;
  }
  if (Message.IsEmpty()) {
    return Context;
  }
  return Context + L": " + Message;
}

} // namespace

ExtException::ExtException(const UnicodeString &Msg) : Exception(Msg) {}

ExtException::ExtException(Exception *E) : Exception(E != nullptr ? E->Message() : UnicodeString()) {
  AddMoreMessages(E);
}

ExtException::ExtException(Exception *E, UnicodeString Msg, UnicodeString HelpKeyword)
    : Exception(MessageWithContext(Msg, E != nullptr ? E->Message() : UnicodeString())), FHelpKeyword(HelpKeyword) {
  AddMoreMessages(E);
}

ExtException::ExtException(UnicodeString Msg, Exception *E, UnicodeString HelpKeyword)
    : Exception(MessageWithContext(Msg, E != nullptr ? E->Message() : UnicodeString())), FHelpKeyword(HelpKeyword) {
  AddMoreMessages(E);
}

ExtException::ExtException(UnicodeString Msg, UnicodeString MoreMessages, UnicodeString HelpKeyword)
    : Exception(Msg), FHelpKeyword(HelpKeyword) {
  if (!MoreMessages.IsEmpty()) {
    FMoreMessages = std::make_unique<TStringList>();
    FMoreMessages->Add(MoreMessages);
  }
}

ExtException::ExtException(UnicodeString Msg, TStrings *MoreMessages, bool Own, UnicodeString HelpKeyword)
    : Exception(Msg), FHelpKeyword(HelpKeyword) {
  if (MoreMessages != nullptr) {
    if (Own) {
      FMoreMessages.reset(MoreMessages);
    } else {
      FMoreMessages = std::make_unique<TStringList>();
      FMoreMessages->AddStrings(MoreMessages);
    }
  }
}

ExtException::~ExtException() = default;

void ExtException::AddMoreMessages(Exception *E) {
  auto *ExtE = dynamic_cast<ExtException *>(E);
  if (ExtE != nullptr && ExtE->MoreMessages() != nullptr) {
    FMoreMessages = std::make_unique<TStringList>();
    FMoreMessages->AddStrings(ExtE->MoreMessages());
  }
}

ExtException *ExtException::CloneFrom(Exception *E) {
  auto *ExtE = dynamic_cast<ExtException *>(E);
  return (ExtE != nullptr) ? ExtE->Clone() : new ExtException(E);
}

ExtException *ExtException::Clone() { return new ExtException(this); }
void ExtException::Rethrow() { throw ExtException(this); }

#define LINSCP_DEFINE_EXCEPTION_METHODS(NAME) \
ExtException *NAME::Clone() { return new NAME(this, UnicodeString()); } \
void NAME::Rethrow() { throw NAME(this, UnicodeString()); }

LINSCP_DEFINE_EXCEPTION_METHODS(ESsh)
LINSCP_DEFINE_EXCEPTION_METHODS(ETerminal)
LINSCP_DEFINE_EXCEPTION_METHODS(ECommand)
LINSCP_DEFINE_EXCEPTION_METHODS(EScp)
LINSCP_DEFINE_EXCEPTION_METHODS(ESkipFile)

EOSExtException::EOSExtException() : ExtException(LastSysErrorMessage()) {}
EOSExtException::EOSExtException(UnicodeString Msg) : ExtException(Msg) {}
EOSExtException::EOSExtException(UnicodeString Msg, int LastError)
    : ExtException(MessageWithContext(Msg, SysErrorMessageForError(LastError))) {}

ExtException *EOSExtException::Clone() { return new EOSExtException(Message()); }
void EOSExtException::Rethrow() { throw EOSExtException(Message()); }

ECRTExtException::ECRTExtException() : EOSExtException(errno == 0 ? UnicodeString(L"CRT error") : SysErrorMessageForError(errno)) {}
ECRTExtException::ECRTExtException(UnicodeString Msg) : EOSExtException(Msg, errno) {}

ExtException *ECRTExtException::Clone() { return new ECRTExtException(Message()); }
void ECRTExtException::Rethrow() { throw ECRTExtException(Message()); }

EFatal::EFatal(Exception *E, UnicodeString Msg, UnicodeString HelpKeyword) : ExtException(E, Msg, HelpKeyword) {}

ExtException *EFatal::Clone() {
  auto *Result = new EFatal(this, UnicodeString());
  Result->SetReopenQueried(FReopenQueried);
  return Result;
}

void EFatal::Rethrow() { throw EFatal(this, UnicodeString()); }

ExtException *ESshFatal::Clone() { return new ESshFatal(this, UnicodeString()); }
void ESshFatal::Rethrow() { throw ESshFatal(this, UnicodeString()); }

ESshTerminate::ESshTerminate(Exception *E, UnicodeString Msg, TOnceDoneOperation AOperation,
                             const UnicodeString &ATargetLocalPath, const UnicodeString &ADestLocalFileName)
    : EFatal(E, Msg), Operation(AOperation), TargetLocalPath(ATargetLocalPath), DestLocalFileName(ADestLocalFileName) {}

ExtException *ESshTerminate::Clone() {
  return new ESshTerminate(this, UnicodeString(), Operation, TargetLocalPath, DestLocalFileName);
}

void ESshTerminate::Rethrow() {
  throw ESshTerminate(this, UnicodeString(), Operation, TargetLocalPath, DestLocalFileName);
}

ECallbackGuardAbort::ECallbackGuardAbort() : EAbort(L"Callback guard abort") {}

void IgnoreException(const std::type_info &ExceptionType) {
  IgnoredExceptionClassNames().insert(NormalizeClassName(UnicodeString(ExceptionType.name())));
}

bool IsInternalException(Exception *E) {
  return E != nullptr && !IsIgnored(E) && IsInternalClass(E);
}

static bool ExceptionMessageInternal(Exception *E, bool Formatted, UnicodeString &Message) {
  if (E == nullptr || dynamic_cast<EAbort *>(E) != nullptr || IsIgnored(E)) {
    Message = UnicodeString();
    return false;
  }

  Message = E->Message();
  if (Message.IsEmpty()) {
    return false;
  }

  if (IsInternalException(E)) {
    Message = UnicodeString(Formatted ? L"Internal error: " : L"Internal error: ") + Message;
  }
  return true;
}

bool ExceptionMessage(Exception *E, UnicodeString &Message) {
  return ExceptionMessageInternal(E, false, Message);
}

bool ExceptionMessageFormatted(Exception *E, UnicodeString &Message) {
  return ExceptionMessageInternal(E, true, Message);
}

bool ShouldDisplayException(Exception *E) {
  UnicodeString Message;
  return ExceptionMessageFormatted(E, Message);
}

TStrings *ExceptionToMoreMessages(Exception *E) {
  UnicodeString Message;
  if (!ExceptionMessage(E, Message)) {
    return nullptr;
  }
  auto *Result = new TStringList();
  Result->Add(Message);
  auto *ExtE = dynamic_cast<ExtException *>(E);
  if (ExtE != nullptr && ExtE->MoreMessages() != nullptr) {
    Result->AddStrings(ExtE->MoreMessages());
  }
  return Result;
}

bool ExceptionFullMessage(Exception *E, UnicodeString &Message) {
  std::unique_ptr<TStrings> Messages(ExceptionToMoreMessages(E));
  if (Messages == nullptr) {
    Message = UnicodeString();
    return false;
  }
  Message = Messages->Text().TrimRight();
  return true;
}

UnicodeString SysErrorMessageForError(int LastError) {
  if (LastError == 0) {
    return L"No system error";
  }
  const char *message = std::strerror(LastError);
  return UTF8ToString(ByteString(message != nullptr ? message : "Unknown system error"));
}

UnicodeString LastSysErrorMessage() {
  return SysErrorMessageForError(errno);
}

Exception *CloneException(Exception *ExceptionValue) {
  if (ExceptionValue == nullptr) {
    return nullptr;
  }
  if (auto *ExtE = dynamic_cast<ExtException *>(ExceptionValue)) {
    return ExtE->Clone();
  }
  return new Exception(ExceptionValue->Message());
}

void RethrowException(Exception *E) {
  if (E == nullptr) {
    return;
  }
  if (auto *ExtE = dynamic_cast<ExtException *>(E)) {
    ExtE->Rethrow();
  }
  throw Exception(E->Message());
}

UnicodeString GetExceptionHelpKeyword(Exception *E) {
  auto *ExtE = dynamic_cast<ExtException *>(E);
  if (ExtE != nullptr) {
    return ExtE->HelpKeyword();
  }
  return IsInternalException(E) ? UnicodeString(L"internal_error") : UnicodeString();
}

UnicodeString MergeHelpKeyword(const UnicodeString &PrimaryHelpKeyword, const UnicodeString &SecondaryHelpKeyword) {
  if (!PrimaryHelpKeyword.IsEmpty() && !IsInternalErrorHelpKeyword(SecondaryHelpKeyword)) {
    return PrimaryHelpKeyword;
  }
  return SecondaryHelpKeyword;
}

bool IsInternalErrorHelpKeyword(const UnicodeString &HelpKeyword) {
  return SameText(HelpKeyword, L"internal_error");
}

UnicodeString AddContextToExceptionMessage(const Exception &E, const UnicodeString &NewContext) {
  return MessageWithContext(NewContext, E.Message());
}

} // namespace linscp
