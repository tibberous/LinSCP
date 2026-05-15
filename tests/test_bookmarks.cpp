#include "linscp/Bookmarks.h"

#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool ok, const char *message) {
  if (!ok) {
    throw std::runtime_error(message);
  }
}

int main() {
  auto *home = new TBookmark();
  home->SetNode(L"servers/prod");
  home->SetName(L"Home");
  home->SetLocal(L"/home/trenton");
  home->SetRemote(L"/var/www");
  home->SetShortCut(100);

  TBookmarkList list;
  list.Add(home);
  require(list.Count() == 1, "bookmark list should contain inserted bookmark");
  require(list.FindByName(L"servers/prod", L"Home") == home, "FindByName should use node/name key");
  require(list.FindByShortCut(100) == home, "FindByShortCut should find nonzero shortcut");
  require(home->GetSideDirectory(osLocal) == L"/home/trenton", "local side should return local path");
  require(home->GetSideDirectory(osRemote) == L"/var/www", "remote side should return remote path");

  list.SetModified(false);
  home->SetRemote(L"/srv/www");
  require(list.Modified(), "bookmark edits should mark owner modified");

  bool duplicateRejected = false;
  auto *duplicate = new TBookmark();
  duplicate->SetNode(L"servers/prod");
  duplicate->SetName(L"Home");
  try {
    list.Add(duplicate);
  } catch (const Exception &) {
    duplicateRejected = true;
    delete duplicate;
  }
  require(duplicateRejected, "duplicate bookmark key should be rejected");

  auto *logs = new TBookmark();
  logs->SetNode(L"servers/prod");
  logs->SetName(L"Logs");
  logs->SetLocal(L"/tmp/logs");
  logs->SetRemote(L"/var/log");
  logs->SetShortCut(200);
  list.Add(logs);
  list.MoveTo(home, logs, true);
  require(list.Bookmarks(0) == logs, "MoveTo before target should move bookmark earlier");

  TBookmarkList copy;
  copy.Assign(&list);
  require(copy.Count() == 2, "Assign should deep-copy bookmarks");
  require(copy.Bookmarks(0) != list.Bookmarks(0), "Assign should create independent bookmark objects");
  require(copy.FindByName(L"servers/prod", L"Logs") != nullptr, "copied list should preserve keys");

  copy.SetNodeOpened(L"servers/prod", true);
  require(copy.NodeOpened(L"SERVERS/PROD"), "NodeOpened should be case-insensitive");
  copy.SetNodeOpened(L"servers/prod", false);
  require(!copy.NodeOpened(L"servers/prod"), "SetNodeOpened false should remove node");

  TShortCuts shortcuts;
  list.ShortCuts(shortcuts);
  require(shortcuts.Count() == 2 && shortcuts.Contains(100) && shortcuts.Contains(200),
          "ShortCuts should collect nonzero shortcuts");

  TBookmarks groups;
  groups.SetSharedBookmarks(&list);
  require(groups.Count() == 1, "shared bookmark group should be stored");
  require(groups.GetSharedBookmarks() != &list, "bookmark group should be copied, not aliased");
  groups.ModifyAll(false);
  require(!groups.GetSharedBookmarks()->Modified(), "ModifyAll(false) should clear modified flags");

  std::cout << "LinSCP Bookmarks port smoke test passed\n";
  return 0;
}
