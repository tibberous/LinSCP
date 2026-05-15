// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/CoreMain.h"
#include "linscp/Interface.h"
#include "linscp/Usage.h"

#include <memory>

namespace linscp {

TConfiguration *Configuration = nullptr;
TStoredSessionList *StoredSessions = nullptr;
TApplicationLog *ApplicationLog = nullptr;
bool AnySession = false;

namespace {
void EnsureApplicationLog() {
  if (ApplicationLog == nullptr) {
    ApplicationLog = new TApplicationLog();
  }
}
} // namespace

TStoredSessionList::TStoredSessionList() = default;
TStoredSessionList::TStoredSessionList(bool ReadOnly) : FReadOnly(ReadOnly) {}
bool TStoredSessionList::ReadOnly() const { return FReadOnly; }
void TStoredSessionList::Load(THierarchicalStorage *Storage) {
  DebugUsedParam(Storage);
  ++FLoadCount;
}
void TStoredSessionList::Save(THierarchicalStorage *Storage, bool All) {
  DebugUsedParam(Storage);
  DebugUsedParam(All);
  ++FSaveCount;
}
void TStoredSessionList::UpdateStaticUsage() {}
int TStoredSessionList::LoadCount() const { return FLoadCount; }
int TStoredSessionList::SaveCount() const { return FSaveCount; }

void CoreLoad() {
  if (Configuration == nullptr) {
    Configuration = CreateConfiguration();
  }

  bool sessionList = true;
  std::unique_ptr<THierarchicalStorage> sessionsStorage(Configuration->CreateScpStorage(sessionList));
  THierarchicalStorage *configStorage = sessionsStorage.get();
  std::unique_ptr<THierarchicalStorage> configStorageAuto;

  if (sessionList) {
    configStorageAuto.reset(Configuration->CreateConfigStorage());
    configStorage = configStorageAuto.get();
  }

  try {
    Configuration->Load(configStorage);
  } catch (Exception &E) {
    ShowExtendedException(&E);
  }

  if (configStorage != nullptr) {
    configStorage->CloseAll();
  }

  delete StoredSessions;
  StoredSessions = new TStoredSessionList();

  try {
    if (sessionsStorage && sessionsStorage->OpenSubKey(Configuration->StoredSessionsSubKey, false)) {
      StoredSessions->Load(sessionsStorage.get());
    }
  } catch (Exception &E) {
    ShowExtendedException(&E);
  }
}

void CoreInitialize() {
  EnsureApplicationLog();
  AppLog(L"CoreInitialize");

  if (Configuration == nullptr) {
    Configuration = CreateConfiguration();
  }

  CoreLoad();
}

void CoreFinalize() {
  try {
    if (Configuration != nullptr) {
      Configuration->Save();
    }
  } catch (Exception &E) {
    ShowExtendedException(&E);
  }

  delete StoredSessions;
  StoredSessions = nullptr;
  delete Configuration;
  Configuration = nullptr;
  delete ApplicationLog;
  ApplicationLog = nullptr;
}

void CoreSetResourceModule(void *ResourceHandle) { DebugUsedParam(ResourceHandle); }

void CoreMaintenanceTask() { AppLog(L"CoreMaintenanceTask"); }

void CoreUpdateFinalStaticUsage() {
  if (!AnySession && Configuration != nullptr && Configuration->Usage() != nullptr) {
    Configuration->Usage()->Inc(L"RunsWithoutSession");
  }
}

UnicodeString NeonVersion() { return L"neon-unlinked"; }
UnicodeString ExpatVersion() { return L"expat-unlinked"; }

} // namespace linscp
