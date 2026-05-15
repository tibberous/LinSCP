#include "linscp/RemoteRights.h"

#include <cassert>
#include <iostream>
#include <stdexcept>

using namespace linscp;

static void expect_text(const TRights &rights, const wchar_t *expected) {
  assert(rights.Text() == UnicodeString(expected));
}

int main() {
  TRights defaultRights(TRights::rfDefault);
  assert(defaultRights.Number() == 0644);
  assert(defaultRights.Octal() == L"0644");
  assert(defaultRights.NumberDecadic() == 644);
  expect_text(defaultRights, L"rw-r--r--");
  assert(defaultRights.GetChmodStr(0) == L"0644");
  assert(defaultRights.GetChmodStr(1) == L"00644");

  TRights parsed;
  parsed.SetText(L"rwxr-xr--");
  assert(parsed.Number() == 0754);
  assert(parsed.Right(TRights::rrUserExec));
  assert(parsed.Right(TRights::rrGroupRead));
  assert(!parsed.Right(TRights::rrOtherWrite));

  parsed.SetReadOnly(true);
  assert(parsed.ReadOnly());
  assert(parsed.Text() == L"r-xr-xr--");

  parsed.SetOctal(L"755");
  assert(parsed.Octal() == L"0755");
  assert(parsed.Text() == L"rwxr-xr-x");

  bool threw = false;
  try {
    parsed.SetOctal(L"0899");
  } catch (const Exception &) {
    threw = true;
  }
  assert(threw);

  TRights undef;
  undef.SetAllowUndef(true);
  undef.AllUndef();
  undef.SetRightUndef(TRights::rrUserRead, TRights::rsYes);
  undef.SetRightUndef(TRights::rrUserWrite, TRights::rsNo);
  assert(undef.IsUndef());
  assert(undef.ModeStr() == L"u+r-w");

  TRights executable(0644);
  executable.AddExecute();
  assert(executable.Text() == L"rwxr-xr-x");

  TRights base(0600);
  TRights overlay(0022);
  TRights combined = base.Combine(overlay);
  assert(combined.Number() == 0022);

  assert(TRights::CalculateFlag(TRights::rgUser, TRights::rlRead) == TRights::rfUserRead);
  assert(TRights::CalculatePermissions(TRights::rgOther, TRights::rlRead, TRights::rlExec) ==
         static_cast<unsigned short>(TRights::rfOtherRead | TRights::rfOtherExec));

  std::cout << "LinSCP RemoteRights port smoke test passed\n";
  return 0;
}
