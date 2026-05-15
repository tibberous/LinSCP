#include "linscp/RemoteTokens.h"

#include <iostream>

using namespace linscp;

int main() {
  TRemoteToken named(L"alice");
  if (!named.NameValid() || named.IDValid() || !named.IsSet() || named.DisplayText() != L"alice") {
    return 1;
  }
  named.SetID(1001);
  if (!named.IDValid() || named.ID() != 1001 || named.LogText() != L"\"alice\" [1001]") {
    return 2;
  }

  TRemoteToken idOnly;
  idOnly.SetID(1002);
  if (idOnly.DisplayText() != L"1002" || named.Compare(idOnly) >= 0) {
    return 3;
  }

  TRemoteTokenList list;
  list.Add(named);
  list.AddUnique(named);
  list.AddUnique(idOnly);
  if (list.Count() != 2 || !list.Exists(L"alice") || list.Find(1002) == nullptr) {
    return 4;
  }

  auto duplicate = list.Duplicate();
  if (duplicate->Count() != 2 || duplicate->Find(L"alice") == nullptr) {
    return 5;
  }

  TTerminal terminal;
  list.Log(&terminal, L"users");
  if (terminal.LogMessages().size() != 3) {
    return 6;
  }

  list.Clear();
  if (list.Count() != 0) {
    return 7;
  }

  std::cout << "LinSCP RemoteTokens port smoke test passed\n";
  return 0;
}
