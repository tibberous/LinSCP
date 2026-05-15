#pragma once

#include "linscp/Compat.h"
#include "linscp/Configuration.h"
#include "linscp/SessionInfo.h"

#include <memory>

namespace linscp {

class TStoredSessionList;

extern TConfiguration *Configuration;
extern TStoredSessionList *StoredSessions;
extern bool AnySession;
extern TApplicationLog *ApplicationLog;

#define APPLOG_INTERNAL(S) \
  do { \
    if (::linscp::ApplicationLog != nullptr && ::linscp::ApplicationLog->Logging()) { \
      ::linscp::ApplicationLog->Log(S); \
    } \
  } while (false)
#define AppLog(S) APPLOG_INTERNAL(S)
#define AppLogFmt(S, F) AppLog(Format(S, F))

class TStoredSessionList : public TObject {
public:
  TStoredSessionList();
  explicit TStoredSessionList(bool ReadOnly);

  bool ReadOnly() const;
  void Load(THierarchicalStorage *Storage);
  void Save(THierarchicalStorage *Storage, bool All = false);
  void UpdateStaticUsage();
  int LoadCount() const;
  int SaveCount() const;

private:
  bool FReadOnly = false;
  int FLoadCount = 0;
  int FSaveCount = 0;
};

void CoreLoad();
void CoreInitialize();
void CoreFinalize();
void CoreSetResourceModule(void *ResourceHandle);
void CoreMaintenanceTask();
void CoreUpdateFinalStaticUsage();

UnicodeString NeonVersion();
UnicodeString ExpatVersion();

} // namespace linscp
