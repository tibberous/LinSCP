#include "linscp/Global.h"
#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool ok, const char *message) {
  if (!ok) {
    throw std::runtime_error(message);
  }
}

int main() {
  UnicodeString empty;
  UnicodeString denormalized = DenormalizeString(empty);
  require(!denormalized.IsEmpty(), "DenormalizeString should encode an empty string as the magic non-empty sentinel");
  require(NormalizeString(denormalized).IsEmpty(), "NormalizeString should decode the magic sentinel back to empty");
  require(NormalizeString(L"regular") == L"regular", "NormalizeString should leave normal values unchanged");

  TCriticalSection criticalSection;
  {
    TGuard guard(&criticalSection);
    {
      TUnguard unguard(&criticalSection);
    }
  }

  require(FLAGSET(0x03, 0x01), "FLAGSET compatibility macro/function should still work");
  require(FLAGCLEAR(0x02, 0x01), "FLAGCLEAR should detect clear flags");
  require(FLAGMASK(true, 0x04) == 0x04, "FLAGMASK true should return the flag");
  require(FLAGMASK(false, 0x04) == 0, "FLAGMASK false should return zero");

  std::cout << "LinSCP Global port smoke test passed" << std::endl;
  return 0;
}
