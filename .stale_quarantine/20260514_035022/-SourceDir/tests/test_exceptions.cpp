#include "linscp/Exceptions.h"

#include <cassert>
#include <iostream>
#include <memory>

using namespace linscp;

int main() {
  Exception base(L"plain failure");
  UnicodeString message;
  assert(ShouldDisplayException(&base));
  assert(ExceptionMessage(&base, message));
  assert(message == L"plain failure");

  EAbort abort(L"do not show");
  assert(!ShouldDisplayException(&abort));

  EAccessViolation access(L"bad pointer");
  assert(IsInternalException(&access));
  assert(ExceptionMessageFormatted(&access, message));
  assert(message.Pos(L"Internal error") == 1);

  ExtException ext(L"outer", L"line one", L"help_topic");
  assert(GetExceptionHelpKeyword(&ext) == L"help_topic");
  std::unique_ptr<TStrings> more(ExceptionToMoreMessages(&ext));
  assert(more != nullptr);
  assert(more->Count() == 2);
  assert((*more)[0] == L"outer");
  assert((*more)[1] == L"line one");

  std::unique_ptr<Exception> clone(CloneException(&ext));
  assert(clone != nullptr);
  assert(clone->Message() == L"outer");

  ESshTerminate term(&base, L"done", odoDisconnect, L"/tmp", L"out.txt");
  assert(term.Operation == odoDisconnect);
  assert(term.TargetLocalPath == L"/tmp");
  assert(term.DestLocalFileName == L"out.txt");

  assert(MergeHelpKeyword(L"primary", L"secondary") == L"primary");
  assert(MergeHelpKeyword(L"", L"secondary") == L"secondary");
  assert(IsInternalErrorHelpKeyword(L"internal_error"));

  UnicodeString contextual = AddContextToExceptionMessage(base, L"while testing");
  assert(contextual == L"while testing: plain failure");

  bool rethrown = false;
  try {
    RethrowException(&ext);
  } catch (const ExtException &caught) {
    rethrown = true;
    assert(caught.Message() == L"outer");
  }
  assert(rethrown);

  std::wcout << L"LinSCP Exceptions port smoke test passed\n";
  return 0;
}
