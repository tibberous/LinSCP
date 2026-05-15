#include "linscp/Configuration.h"
#include "linscp/Usage.h"

#include <cassert>
#include <iostream>
#include <cstdio>

using namespace linscp;

int main() {
  TConfiguration config;
  assert(config.Storage() == stIniFile);
  assert(config.IniFileStorageName() == L"config.ini");
  assert(config.RegistryStorageKey() == L"Software/LinSCP/LinSCP");
  assert(config.Persistent());
  assert(config.QueueTransfersLimit == 2);
  assert(config.HasLocalPortNumberLimits() == false);
  config.LocalPortNumberMin = 50000;
  config.LocalPortNumberMax = 50010;
  assert(config.HasLocalPortNumberLimits());

  RawByteString encrypted = config.EncryptPassword(L"secret", L"site");
  assert(config.DecryptPassword(encrypted, L"site") == L"secret");
  assert(config.StronglyRecryptPassword(encrypted, L"site") != encrypted);

  TSshHostCA host;
  host.Name = L"example";
  host.PublicKey = RawByteString("ssh-ed25519 AAAA");
  host.ValidityExpression = L"*.example.com";
  host.PermitRsaSha1 = true;

  TSshHostCAList list;
  THierarchicalStorage hostStorage(L"nul");
  hostStorage.OpenRootKey(true);
  if (hostStorage.OpenSubKey(host.Name, true)) {
    host.Save(&hostStorage);
    hostStorage.CloseSubKey();
  }
  list.Load(&hostStorage);
  assert(list.GetCount() == 1);
  assert(list.Find(L"example") != nullptr);
  assert(list.Find(L"example")->PublicKey == RawByteString("ssh-ed25519 AAAA"));
  assert(list.Find(L"example")->PermitRsaSha1 == true);

  config.SetSshHostCAList(&list);
  assert(config.SshHostCAList()->GetCount() == 1);
  assert(config.ActiveSshHostCAList()->GetCount() == 1);

  const UnicodeString exported(L"build/linscp-config-test.ini");
  std::remove("build/linscp-config-test.ini");
  std::remove("build/linscp-explicit.ini");
  config.Export(exported);

  TConfiguration loaded;
  loaded.QueueTransfersLimit = 99;
  loaded.Import(exported);
  assert(loaded.QueueTransfersLimit == 2);
  assert(loaded.SshHostCAList()->Find(L"example") != nullptr);
  assert(loaded.Usage() != nullptr);

  config.SetExplicitIniFileStorageName(L"build/linscp-explicit.ini");
  assert(config.IniFileStorageName() == L"build/linscp-explicit.ini");
  config.SetNulStorage();
  assert(config.Storage() == stNul);
  assert(config.Persistent() == false);

  TShortCuts shortcuts;
  shortcuts.Add(42);
  assert(shortcuts.Has(42));
  assert(!shortcuts.Has(43));

  std::cout << "LinSCP Configuration port smoke test passed\n";
  return 0;
}
