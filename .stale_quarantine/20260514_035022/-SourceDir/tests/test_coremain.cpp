#include "linscp/CoreMain.h"
#include "linscp/Usage.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  assert(Configuration == nullptr);
  assert(StoredSessions == nullptr);
  assert(ApplicationLog == nullptr);

  CoreInitialize();
  assert(Configuration != nullptr);
  assert(StoredSessions != nullptr);
  assert(ApplicationLog != nullptr);
  assert(StoredSessions->LoadCount() >= 0);

  AnySession = false;
  CoreUpdateFinalStaticUsage();
  assert(Configuration->Usage()->Serialize().Pos(L"RunsWithoutSession=") > 0);

  CoreMaintenanceTask();
  CoreSetResourceModule(reinterpret_cast<void *>(0x1234));
  assert(NeonVersion() == L"neon-unlinked");
  assert(ExpatVersion() == L"expat-unlinked");

  CoreFinalize();
  assert(Configuration == nullptr);
  assert(StoredSessions == nullptr);
  assert(ApplicationLog == nullptr);

  std::cout << "LinSCP CoreMain lifecycle smoke test passed\n";
  return 0;
}
