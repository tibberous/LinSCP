#include "linscp/Usage.h"
#include "linscp/Configuration.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  TConfiguration config;
  config.CompoundVersion = 30000;
  TUsage usage(&config);

  assert(!usage.Get(L"FirstUse").IsEmpty());
  assert(usage.Get(L"FirstVersion") == L"30000");
  assert(usage.CalculateCounterSize(0) == 0);
  assert(usage.CalculateCounterSize(1) == 1);
  assert(usage.CalculateCounterSize(20480) == 2);

  usage.Set(L"Mode", L"test");
  assert(usage.Get(L"Mode") == L"test");
  assert(usage.Inc(L"Runs") == 1);
  assert(usage.Inc(L"Runs", 2) == 3);
  usage.SetMax(L"Peak", 10);
  usage.SetMax(L"Peak", 4);

  UnicodeString serialized = usage.Serialize(L"&", L"runs");
  assert(serialized.UpperCase().Pos(L"RUNS") > 0);

  THierarchicalStorage storage(L"memory");
  usage.Save(&storage);

  TUsage loaded(&config);
  loaded.SetCollect(false);
  loaded.SetCollect(true);
  loaded.Load(&storage);
  assert(loaded.Get(L"Mode") == L"test");
  assert(loaded.Inc(L"Runs") == 4);

  usage.Set(LastInternalExceptionCounter, L"boom");
  usage.Reset();
  assert(usage.Get(LastInternalExceptionCounter).IsEmpty());

  std::cout << "LinSCP Usage port smoke test passed\n";
  return 0;
}
