#pragma once

#include "linscp/Compat.h"

#include <ostream>
#include <vector>

namespace linscp {

class TAppCoreResult {
public:
  int ExitCode = 0;
  std::vector<UnicodeString> Lines;

  void Add(const UnicodeString &line) { Lines.push_back(line); }
};

class TLinScpAppCore : public TObject {
public:
  TAppCoreResult Run(const std::vector<UnicodeString> &args);
  static UnicodeString Version();
  static UnicodeString HelpText();

private:
  TAppCoreResult RunOpen(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunScript(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunScriptFile(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunScriptDoctor(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunScriptPlan(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunCompatibilityMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunHelpMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunResourceMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueryPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLocalList(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLocalFind(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemotePathPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunCopyParamPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunCopyParamMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunFileMaskMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunFileMaskTest(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProgressPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProgressStatePreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunFileBufferPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteFilePreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteFileMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRightsPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProtocolCapabilities(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionCapabilities(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunUrlPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionUrlPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunGenerateUrl(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionGenerateUrl(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunKeyCopyId(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionKeyCopyId(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunConfigDump();
  TAppCoreResult RunCoreStatus();
  TAppCoreResult RunPortingStatus();
  TAppCoreResult RunPortingAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProjectInfo();
  TAppCoreResult RunSkeletonStatus();
  TAppCoreResult RunSelfTest();
  TAppCoreResult RunStoreStatus();
  TAppCoreResult RunStoreInit();
  TAppCoreResult RunSystemDoctor(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestDoctor(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestScript(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestReport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestBundle(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestEnv(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestChecklist(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLiveTestStatus(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunVersionSchemaAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseReadiness(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunPostPortAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunFinishLineAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunShipProofAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunGuiProofScript(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunShipProofBundle(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunShipProofFolderAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunShipProofCertificate(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseManifest(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseChecklist(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseSignoff(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseEvidencePack(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseEvidenceAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseEvidenceIndex(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseEvidenceSeal(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseWorkspaceAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleaseHandoffPlan(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunReleasePackageAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunHandbookAudit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionSave(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionList();
  TAppCoreResult RunSessionSearch(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionOpen(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionInfo(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionTouch(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionRecent(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionHistory(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionDoctor(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionSecurityPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionOptionMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionDataMap(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionDefaultsPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionDiffPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionLogPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionImportPreview(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionImportPlan(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionImportApply(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionImportVerify(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunWinSCPDiscover(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunWinSCPImport(const std::vector<UnicodeString> &args, size_t startIndex, bool applyMode, bool autoMode);
  TAppCoreResult RunSessionNote(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionTags(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionGroup(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionPin(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionSync();
  TAppCoreResult RunSiteDelete(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSiteRename(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSiteClone(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionExportOne(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSiteExport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSiteImport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLogCommand(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSettingList();
  TAppCoreResult RunSettingGet(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSettingSet(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSettingDelete(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunBookmarkList();
  TAppCoreResult RunBookmarkSave(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunBookmarkDelete(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunBookmarkOpen(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunTransfer(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &direction);
  TAppCoreResult RunSessionTransfer(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &direction);
  TAppCoreResult RunRemoteCommand(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &action);
  TAppCoreResult RunRemoteChmod(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteProperties(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunLocalChecksum(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteChecksum(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionChecksum(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteExec(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteEdit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunRemoteTerminal(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunConnectionTest(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionConnectionTest(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSynchronize(const std::vector<UnicodeString> &args, size_t startIndex);

  TAppCoreResult RunQueueAdd(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueList();
  TAppCoreResult RunQueuePlan(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueOrder(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueMove(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueSearch(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueClone(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueEdit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueRequeue(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueuePriority(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueRepair(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueSummary();
  TAppCoreResult RunQueuePrune(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueDedupe(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueExport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueExportOne(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueImport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueDoctor(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueFailures(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProfileExport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProfileImport(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProfileDoctor(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProfileDiff(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunProfileSnapshot(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueDelete(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueClear(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunQueueState(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &state, const UnicodeString &verb);
  TAppCoreResult RunQueueRun(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionRemoteCommand(const std::vector<UnicodeString> &args, size_t startIndex, const UnicodeString &action);
  TAppCoreResult RunSessionExec(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionEdit(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionTerminal(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunSessionChmod(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunHostFingerprint(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunKeyGenerate(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunKeyInfo(const std::vector<UnicodeString> &args, size_t startIndex);
  TAppCoreResult RunKeyPublic(const std::vector<UnicodeString> &args, size_t startIndex);
};

std::string NarrowForConsole(const UnicodeString &value);
std::vector<UnicodeString> ArgsFromCharArgv(int argc, char **argv);
int RunLinScpCli(int argc, char **argv, std::ostream &out, std::ostream &err);

} // namespace linscp
