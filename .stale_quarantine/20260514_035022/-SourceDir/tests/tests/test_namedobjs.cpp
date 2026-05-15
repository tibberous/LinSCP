#include "linscp/NamedObjs.h"
#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool ok, const char *message) {
  if (!ok) {
    throw std::runtime_error(message);
  }
}

int main() {
  TNamedObject visibleZ(L"Zed 10");
  TNamedObject visibleA(L"zed 2");
  require(visibleZ.Compare(&visibleA) > 0, "logical compare should sort zed 2 before zed 10");

  TNamedObjectList list;
  list.Add(new TNamedObject(L"Bravo"));
  list.Add(new TNamedObject(L"alpha"));
  list.Add(new TNamedObject(L"_!_Hidden"));

  require(list.CountIncludingHidden() == 3, "list should include hidden objects in full count");
  require(list.Count() == 2, "visible count should exclude hidden entries");
  require(list.AtObject(0)->IsSameName(L"alpha"), "AtObject should skip hidden entries and return sorted alpha first");
  require(list.FindByName(L"BRAVO") != nullptr, "FindByName should be case-insensitive");
  require(list.FindByName(L"_!_Hidden") != nullptr, "FindByName should search hidden entries too");

  TNamedObject candidate(L"alpha");
  candidate.MakeUniqueIn(&list);
  require(candidate.IsSameName(L"alpha (1)"), "MakeUniqueIn should append numeric suffix for duplicate names");

  TNamedObject candidate2(L"alpha (1)");
  list.Add(new TNamedObject(L"alpha (1)"));
  candidate2.MakeUniqueIn(&list);
  require(candidate2.IsSameName(L"alpha (2)"), "MakeUniqueIn should increment existing numeric suffix");

  std::cout << "LinSCP NamedObjs port smoke test passed" << std::endl;
  return 0;
}
