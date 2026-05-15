#include "linscp/AppCore.h"
#include "linscp/Console.h"

#include <cassert>
#include <sstream>
#include <fstream>
#include <filesystem>
#include <cstdlib>

using namespace linscp;

int main() {
  const std::filesystem::path db = std::filesystem::temp_directory_path() / "linscp-appcore-test.sqlite3";
  const std::filesystem::path cfg = std::filesystem::temp_directory_path() / "linscp-appcore-test.ini";
  std::filesystem::remove(db);
  std::filesystem::remove(cfg);
  setenv("LINSCP_DB_PATH", db.string().c_str(), 1);
  setenv("LINSCP_CONFIG_PATH", cfg.string().c_str(), 1);
  TLinScpAppCore app;

  TAppCoreResult version = app.Run({L"--version"});
  assert(version.ExitCode == 0);
  assert(version.Lines.at(0).Pos(L"LinSCP core runner") == 1);

  TAppCoreResult status = app.Run({L"--core-status"});
  assert(status.ExitCode == 0);
  bool sawIni = false;
  bool sawLiveNetwork = false;
  bool sawGui = false;
  for (const UnicodeString &line : status.Lines) {
    sawIni = sawIni || line.Pos(L"registry-storage=sqlite+ini-layered") == 1;
    sawLiveNetwork = sawLiveNetwork || (line.Pos(L"live-network=") == 1 && line.Pos(L"remote-mkdir-delete-rename-copy-symlink-chmod-exec-recursive-delete-via-openssh-backend") > 0);
    sawGui = sawGui || line.Pos(L"gui=tk-two-pane-launcher-ready") == 1;
  }
  assert(sawIni);
  assert(sawLiveNetwork);
  assert(sawGui);

  TAppCoreResult portingStatus = app.Run({L"porting-status"});
  assert(portingStatus.ExitCode == 0);
  bool sawPortingComplete = false;
  bool sawPortingZeroFiles = false;
  for (const UnicodeString &line : portingStatus.Lines) {
    sawPortingComplete = sawPortingComplete || line == L"porting-status-state=complete";
    sawPortingZeroFiles = sawPortingZeroFiles || line == L"winscp-source-reference-files-left=0";
  }
  assert(sawPortingComplete);
  assert(sawPortingZeroFiles);

  TAppCoreResult portingAudit = app.Run({L"porting-audit", L"--strict"});
  assert(portingAudit.ExitCode == 0);
  bool sawPortingAuditComplete = false;
  bool sawPortingAuditZeroLines = false;
  for (const UnicodeString &line : portingAudit.Lines) {
    sawPortingAuditComplete = sawPortingAuditComplete || line == L"porting-audit-state=complete";
    sawPortingAuditZeroLines = sawPortingAuditZeroLines || line == L"porting-source-lines-left=0";
  }
  assert(sawPortingAuditComplete);
  assert(sawPortingAuditZeroLines);

  TAppCoreResult versionSchemaAudit = app.Run({L"version-schema-audit", L"--strict"});
  assert(versionSchemaAudit.ExitCode == 0);
  bool sawVersionSchemaStart = false;
  bool sawVersionSchemaPass = false;
  bool sawExpectedSchema194 = false;
  for (const UnicodeString &line : versionSchemaAudit.Lines) {
    sawVersionSchemaStart = sawVersionSchemaStart || line == L"version-schema-audit=start";
    sawVersionSchemaPass = sawVersionSchemaPass || line == L"version-schema-audit=pass";
    sawExpectedSchema194 = sawExpectedSchema194 || line == L"expected-schema-version=213";
  }
  assert(sawVersionSchemaStart);
  assert(sawVersionSchemaPass);
  assert(sawExpectedSchema194);

  TAppCoreResult shipProofAudit = app.Run({L"ship-proof-audit"});
  assert(shipProofAudit.ExitCode == 0);
  bool sawShipProofStart = false;
  bool sawShipProofPass = false;
  bool sawShipProofPending = false;
  for (const UnicodeString &line : shipProofAudit.Lines) {
    sawShipProofStart = sawShipProofStart || line == L"ship-proof-audit=start";
    sawShipProofPass = sawShipProofPass || line == L"ship-proof-audit=pass";
    sawShipProofPending = sawShipProofPending || line == L"ship-proof-state=proof-pending";
  }
  assert(sawShipProofStart);
  assert(sawShipProofPass);
  assert(sawShipProofPending);

  TAppCoreResult guiProofScript = app.Run({L"gui-proof-script", L"--write", UnicodeString((std::filesystem::temp_directory_path() / "linscp-gui-smoke-test.sh").string())});
  assert(guiProofScript.ExitCode == 0);
  bool sawGuiProofStart = false;
  bool sawGuiProofReady = false;
  bool sawGuiSmokeCommand = false;
  for (const UnicodeString &line : guiProofScript.Lines) {
    sawGuiProofStart = sawGuiProofStart || line == L"gui-proof-script=start";
    sawGuiProofReady = sawGuiProofReady || line == L"gui-proof-script=ready";
    sawGuiSmokeCommand = sawGuiSmokeCommand || line.Pos(L"gui-smoke-command=./linscp-gui --smoke") == 1;
  }
  assert(sawGuiProofStart);
  assert(sawGuiProofReady);
  assert(sawGuiSmokeCommand);

  TAppCoreResult releaseReadiness = app.Run({L"release-readiness"});
  bool sawReleaseReadinessStart = false;
  bool sawReleaseReadinessPass = false;
  for (const UnicodeString &line : releaseReadiness.Lines) {
    sawReleaseReadinessStart = sawReleaseReadinessStart || line == L"release-readiness=start";
    sawReleaseReadinessPass = sawReleaseReadinessPass || line == L"release-readiness=pass";
  }
  assert(sawReleaseReadinessStart);
  assert(sawReleaseReadinessPass);

  TAppCoreResult postPortAudit = app.Run({L"post-port-audit"});
  assert(postPortAudit.ExitCode == 0);
  bool sawPostPortAuditStart = false;
  bool sawPostPortAuditPass = false;
  bool sawPostPortSourceFinished = false;
  for (const UnicodeString &line : postPortAudit.Lines) {
    sawPostPortAuditStart = sawPostPortAuditStart || line == L"post-port-audit=start";
    sawPostPortAuditPass = sawPostPortAuditPass || line == L"post-port-audit=pass";
    sawPostPortSourceFinished = sawPostPortSourceFinished || line == L"finish-state=source-port-finished";
  }
  assert(sawPostPortAuditStart);
  assert(sawPostPortAuditPass);
  assert(sawPostPortSourceFinished);


  TAppCoreResult finishLineAudit = app.Run({L"finish-line-audit"});
  assert(finishLineAudit.ExitCode == 0);
  bool sawFinishLineStart = false;
  bool sawFinishLinePass = false;
  bool sawShipBlockers = false;
  for (const UnicodeString &line : finishLineAudit.Lines) {
    sawFinishLineStart = sawFinishLineStart || line == L"finish-line-audit=start";
    sawFinishLinePass = sawFinishLinePass || line == L"finish-line-audit=pass";
    sawShipBlockers = sawShipBlockers || line == L"ship-blocker-count=2";
  }
  assert(sawFinishLineStart);
  assert(sawFinishLinePass);
  assert(sawShipBlockers);

  TAppCoreResult liveDoctor = app.Run({L"live-test-doctor"});
  assert(liveDoctor.ExitCode == 0);
  bool sawLiveDoctorStart = false;
  bool sawLiveDoctorWarn = false;
  bool sawLiveDoctorZeroPorting = false;
  for (const UnicodeString &line : liveDoctor.Lines) {
    sawLiveDoctorStart = sawLiveDoctorStart || line == L"live-test-doctor=start";
    sawLiveDoctorWarn = sawLiveDoctorWarn || line == L"live-test-doctor=warn";
    sawLiveDoctorZeroPorting = sawLiveDoctorZeroPorting || line == L"porting-source-files-left=0";
  }
  assert(sawLiveDoctorStart);
  assert(sawLiveDoctorWarn);
  assert(sawLiveDoctorZeroPorting);

  TAppCoreResult liveDoctorRequire = app.Run({L"live-test-doctor", L"--require-target"});
  assert(liveDoctorRequire.ExitCode != 0);

  TAppCoreResult liveScript = app.Run({L"live-test-script", L"sftp://demo@example.com/tmp", L"--dry-run-only"});
  assert(liveScript.ExitCode == 0);
  bool sawLiveScriptReady = false;
  bool sawLiveScriptDownload = false;
  for (const UnicodeString &line : liveScript.Lines) {
    sawLiveScriptReady = sawLiveScriptReady || line == L"live-test-script=ready";
    sawLiveScriptDownload = sawLiveScriptDownload || (line.Pos(L"live-script-line=") == 1 && line.Pos(L"download") > 0 && line.Pos(L"--dry-run") > 0);
  }
  assert(sawLiveScriptReady);
  assert(sawLiveScriptDownload);

  const std::filesystem::path liveLog = std::filesystem::temp_directory_path() / "linscp-live-report-test.log";
  {
    std::ofstream out(liveLog);
    out << "./linscp connection-test sftp://demo@example.com/tmp --dry-run\n";
    out << "./linscp remote-mkdir sftp://demo@example.com/tmp /tmp/linscp-live-smoke --dry-run\n";
    out << "./linscp upload sftp://demo@example.com/tmp README.md /tmp/linscp-live-smoke/linscp-live-smoke.txt --dry-run\n";
    out << "./linscp download sftp://demo@example.com/tmp /tmp/linscp-live-smoke/linscp-live-smoke.txt build/live-smoke-download.md --dry-run\n";
    out << "./linscp remote-rename sftp://demo@example.com/tmp /tmp/linscp-live-smoke/linscp-live-smoke.txt /tmp/linscp-live-smoke/linscp-live-smoke-renamed.txt --dry-run\n";
    out << "./linscp remote-delete sftp://demo@example.com/tmp /tmp/linscp-live-smoke/linscp-live-smoke-renamed.txt --dry-run\n";
  }
  TAppCoreResult liveReport = app.Run({L"live-test-report", UnicodeString(liveLog.string()), L"--strict"});
  assert(liveReport.ExitCode == 0);
  bool sawLiveReportDone = false;
  bool sawLiveReportComplete = false;
  bool sawLiveReportUpload = false;
  for (const UnicodeString &line : liveReport.Lines) {
    sawLiveReportDone = sawLiveReportDone || line == L"live-test-report=done";
    sawLiveReportComplete = sawLiveReportComplete || line == L"live-test-report-state=complete-dry-run";
    sawLiveReportUpload = sawLiveReportUpload || line == L"step-upload=seen";
  }
  assert(sawLiveReportDone);
  assert(sawLiveReportComplete);
  assert(sawLiveReportUpload);

  const std::filesystem::path liveBundle = std::filesystem::temp_directory_path() / "linscp-live-bundle-test";
  std::filesystem::remove_all(liveBundle);
  TAppCoreResult liveBundleResult = app.Run({L"live-test-bundle", L"sftp://demo@example.com/tmp", L"--dir", UnicodeString(liveBundle.string()), L"--force"});
  assert(liveBundleResult.ExitCode == 0);
  bool sawLiveBundleReady = false;
  bool sawLiveBundleScript = false;
  for (const UnicodeString &line : liveBundleResult.Lines) {
    sawLiveBundleReady = sawLiveBundleReady || line == L"live-test-bundle=ready";
    sawLiveBundleScript = sawLiveBundleScript || line.Pos(L"script-output=") == 1;
  }
  assert(sawLiveBundleReady);
  assert(sawLiveBundleScript);
  assert(std::filesystem::exists(liveBundle / "live-smoke.sh"));
  assert(std::filesystem::exists(liveBundle / "README.txt"));

  const std::filesystem::path shipProofBundle = std::filesystem::temp_directory_path() / "linscp-ship-proof-bundle-test";
  std::filesystem::remove_all(shipProofBundle);
  TAppCoreResult shipProofBundleResult = app.Run({L"ship-proof-bundle", L"sftp://demo@example.com/tmp", L"--dir", UnicodeString(shipProofBundle.string()), L"--force"});
  assert(shipProofBundleResult.ExitCode == 0);
  bool sawShipProofBundleStart = false;
  bool sawShipProofBundleReady = false;
  bool sawVerifyScript = false;
  for (const UnicodeString &line : shipProofBundleResult.Lines) {
    sawShipProofBundleStart = sawShipProofBundleStart || line == L"ship-proof-bundle=start";
    sawShipProofBundleReady = sawShipProofBundleReady || line == L"ship-proof-bundle=ready";
    sawVerifyScript = sawVerifyScript || line.Pos(L"verify-script-output=") == 1;
  }
  assert(sawShipProofBundleStart);
  assert(sawShipProofBundleReady);
  assert(sawVerifyScript);
  assert(std::filesystem::exists(shipProofBundle / "live-smoke-bundle" / "live-smoke.sh"));
  assert(std::filesystem::exists(shipProofBundle / "gui-smoke.sh"));
  assert(std::filesystem::exists(shipProofBundle / "verify-ship-proof.sh"));
  assert(std::filesystem::exists(shipProofBundle / "run-all-proof.sh"));
  assert(std::filesystem::exists(shipProofBundle / "README.txt"));

  TAppCoreResult shipProofFolderAudit = app.Run({L"ship-proof-folder-audit", UnicodeString(shipProofBundle.string()), L"--strict"});
  bool sawShipProofFolderAuditStart = false;
  bool sawShipProofFolderAuditPass = false;
  bool sawShipProofFolderReady = false;
  for (const UnicodeString &line : shipProofFolderAudit.Lines) {
    sawShipProofFolderAuditStart = sawShipProofFolderAuditStart || line == L"ship-proof-folder-audit=start";
    sawShipProofFolderAuditPass = sawShipProofFolderAuditPass || line == L"ship-proof-folder-audit=pass";
    sawShipProofFolderReady = sawShipProofFolderReady || line == L"ship-proof-folder-state=ready-to-run";
  }
  assert(shipProofFolderAudit.ExitCode == 0);
  assert(sawShipProofFolderAuditStart);
  assert(sawShipProofFolderAuditPass);
  assert(sawShipProofFolderReady);

  TAppCoreResult shipProofCertificate = app.Run({L"ship-proof-certificate", UnicodeString(shipProofBundle.string())});
  assert(shipProofCertificate.ExitCode == 0);
  bool sawShipProofCertificateStart = false;
  bool sawShipProofCertificatePending = false;
  bool sawShipProofCertificateState = false;
  for (const UnicodeString &line : shipProofCertificate.Lines) {
    sawShipProofCertificateStart = sawShipProofCertificateStart || line == L"ship-proof-certificate=start";
    sawShipProofCertificatePending = sawShipProofCertificatePending || line == L"ship-proof-certificate=pending";
    sawShipProofCertificateState = sawShipProofCertificateState || line == L"certificate-state=pending-proof";
  }
  assert(sawShipProofCertificateStart);
  assert(sawShipProofCertificatePending);
  assert(sawShipProofCertificateState);

  TAppCoreResult shipProofCertificateRequireLogs = app.Run({L"ship-proof-certificate", UnicodeString(shipProofBundle.string()), L"--require-logs"});
  assert(shipProofCertificateRequireLogs.ExitCode != 0);

  TAppCoreResult releaseManifest = app.Run({L"release-manifest", L"--bundle", UnicodeString(shipProofBundle.string())});
  assert(releaseManifest.ExitCode == 0);
  bool sawReleaseManifestStart = false;
  bool sawReleaseManifestPass = false;
  bool sawReleaseManifestReady = false;
  bool sawReleaseManifestBinary = false;
  for (const UnicodeString &line : releaseManifest.Lines) {
    sawReleaseManifestStart = sawReleaseManifestStart || line == L"release-manifest=start";
    sawReleaseManifestPass = sawReleaseManifestPass || line == L"release-manifest=pass";
    sawReleaseManifestReady = sawReleaseManifestReady || line == L"release-manifest-state=ready-pending-proof";
    sawReleaseManifestBinary = sawReleaseManifestBinary || line.Pos(L"artifact.binary=") == 1;
  }
  assert(sawReleaseManifestStart);
  assert(sawReleaseManifestPass);
  assert(sawReleaseManifestReady);
  assert(sawReleaseManifestBinary);

  TAppCoreResult releaseManifestRequireProof = app.Run({L"release-manifest", L"--bundle", UnicodeString(shipProofBundle.string()), L"--require-proof"});
  assert(releaseManifestRequireProof.ExitCode != 0);


  TAppCoreResult releaseChecklist = app.Run({L"release-checklist", L"--bundle", UnicodeString(shipProofBundle.string())});
  assert(releaseChecklist.ExitCode == 0);
  bool sawReleaseChecklistStart = false;
  bool sawReleaseChecklistPass = false;
  bool sawReleaseChecklistPending = false;
  for (const UnicodeString &line : releaseChecklist.Lines) {
    sawReleaseChecklistStart = sawReleaseChecklistStart || line == L"release-checklist=start";
    sawReleaseChecklistPass = sawReleaseChecklistPass || line == L"release-checklist=pass";
    sawReleaseChecklistPending = sawReleaseChecklistPending || line == L"release-checklist-state=ready-pending-proof";
  }
  assert(sawReleaseChecklistStart);
  assert(sawReleaseChecklistPass);
  assert(sawReleaseChecklistPending);

  TAppCoreResult releaseChecklistRequireProof = app.Run({L"release-checklist", L"--bundle", UnicodeString(shipProofBundle.string()), L"--require-proof"});
  assert(releaseChecklistRequireProof.ExitCode != 0);

  TAppCoreResult releaseSignoff = app.Run({L"release-signoff", L"--bundle", UnicodeString(shipProofBundle.string())});
  assert(releaseSignoff.ExitCode == 0);
  bool sawReleaseSignoffStart = false;
  bool sawReleaseSignoffPending = false;
  bool sawReleaseSignoffPassGate = false;
  for (const UnicodeString &line : releaseSignoff.Lines) {
    sawReleaseSignoffStart = sawReleaseSignoffStart || line == L"release-signoff=start";
    sawReleaseSignoffPending = sawReleaseSignoffPending || line == L"release-signoff-state=pending-live-proof";
    sawReleaseSignoffPassGate = sawReleaseSignoffPassGate || line.Pos(L"gate.01-version-schema=ok") == 1;
  }
  assert(sawReleaseSignoffStart);
  assert(sawReleaseSignoffPending);
  assert(sawReleaseSignoffPassGate);

  TAppCoreResult releaseSignoffRequireProof = app.Run({L"release-signoff", L"--bundle", UnicodeString(shipProofBundle.string()), L"--require-proof"});
  assert(releaseSignoffRequireProof.ExitCode != 0);

  const std::filesystem::path releaseEvidence = std::filesystem::temp_directory_path() / "linscp-release-evidence-test";
  std::filesystem::remove_all(releaseEvidence);
  TAppCoreResult releaseEvidencePack = app.Run({L"release-evidence-pack", L"--bundle", UnicodeString(shipProofBundle.string()), L"--dir", UnicodeString(releaseEvidence.string()), L"--force"});
  assert(releaseEvidencePack.ExitCode == 0);
  bool sawReleaseEvidenceStart = false;
  bool sawReleaseEvidencePending = false;
  bool sawReleaseEvidenceSummary = false;
  for (const UnicodeString &line : releaseEvidencePack.Lines) {
    sawReleaseEvidenceStart = sawReleaseEvidenceStart || line == L"release-evidence-pack=start";
    sawReleaseEvidencePending = sawReleaseEvidencePending || line == L"release-evidence-pack=pending";
    sawReleaseEvidenceSummary = sawReleaseEvidenceSummary || line.Pos(L"evidence-summary=") == 1;
  }
  assert(sawReleaseEvidenceStart);
  assert(sawReleaseEvidencePending);
  assert(sawReleaseEvidenceSummary);
  assert(std::filesystem::exists(releaseEvidence / "RELEASE_EVIDENCE_PACK.txt"));
  assert(std::filesystem::exists(releaseEvidence / "README.txt"));
  assert(std::filesystem::exists(releaseEvidence / "scripts" / "run-all-proof.sh"));
  assert(std::filesystem::exists(releaseEvidence / "reports" / "LINSCP_RELEASE_SIGNOFF.txt"));

  TAppCoreResult releaseEvidencePackRequireProof = app.Run({L"release-evidence-pack", L"--bundle", UnicodeString(shipProofBundle.string()), L"--dir", UnicodeString(releaseEvidence.string()), L"--force", L"--require-proof"});
  assert(releaseEvidencePackRequireProof.ExitCode != 0);

  TAppCoreResult releaseEvidenceAudit = app.Run({L"release-evidence-audit", UnicodeString(releaseEvidence.string())});
  assert(releaseEvidenceAudit.ExitCode == 0);
  bool sawReleaseEvidenceAuditStart = false;
  bool sawReleaseEvidenceAuditPending = false;
  bool sawReleaseEvidenceAuditRunAll = false;
  for (const UnicodeString &line : releaseEvidenceAudit.Lines) {
    sawReleaseEvidenceAuditStart = sawReleaseEvidenceAuditStart || line == L"release-evidence-audit=start";
    sawReleaseEvidenceAuditPending = sawReleaseEvidenceAuditPending || line == L"release-evidence-audit=pending";
    sawReleaseEvidenceAuditRunAll = sawReleaseEvidenceAuditRunAll || line.Pos(L"required.run-all-proof=ok") == 1;
  }
  assert(sawReleaseEvidenceAuditStart);
  assert(sawReleaseEvidenceAuditPending);
  assert(sawReleaseEvidenceAuditRunAll);

  TAppCoreResult releaseEvidenceAuditRequireProof = app.Run({L"release-evidence-audit", UnicodeString(releaseEvidence.string()), L"--require-proof"});
  assert(releaseEvidenceAuditRequireProof.ExitCode != 0);

  const std::filesystem::path releaseEvidenceIndex = releaseEvidence / "EVIDENCE_INDEX.txt";
  std::filesystem::remove(releaseEvidenceIndex);
  TAppCoreResult releaseEvidenceIndexResult = app.Run({L"release-evidence-index", UnicodeString(releaseEvidence.string()), L"--write", UnicodeString(releaseEvidenceIndex.string())});
  assert(releaseEvidenceIndexResult.ExitCode == 0);
  bool sawReleaseEvidenceIndexStart = false;
  bool sawReleaseEvidenceIndexPending = false;
  bool sawReleaseEvidenceIndexWrite = false;
  for (const UnicodeString &line : releaseEvidenceIndexResult.Lines) {
    sawReleaseEvidenceIndexStart = sawReleaseEvidenceIndexStart || line == L"release-evidence-index=start";
    sawReleaseEvidenceIndexPending = sawReleaseEvidenceIndexPending || line == L"release-evidence-index=pending";
    sawReleaseEvidenceIndexWrite = sawReleaseEvidenceIndexWrite || line.Pos(L"release-evidence-index-write=ok") == 1;
  }
  assert(sawReleaseEvidenceIndexStart);
  assert(sawReleaseEvidenceIndexPending);
  assert(sawReleaseEvidenceIndexWrite);
  assert(std::filesystem::exists(releaseEvidenceIndex));

  TAppCoreResult releaseEvidenceIndexRequireProof = app.Run({L"release-evidence-index", UnicodeString(releaseEvidence.string()), L"--require-proof"});
  assert(releaseEvidenceIndexRequireProof.ExitCode != 0);

  const std::filesystem::path releaseEvidenceSeal = releaseEvidence / "RELEASE_EVIDENCE_SEAL.txt";
  std::filesystem::remove(releaseEvidenceSeal);
  TAppCoreResult releaseEvidenceSealResult = app.Run({L"release-evidence-seal", UnicodeString(releaseEvidence.string()), L"--write", UnicodeString(releaseEvidenceSeal.string())});
  assert(releaseEvidenceSealResult.ExitCode == 0);
  bool sawReleaseEvidenceSealStart = false;
  bool sawReleaseEvidenceSealPending = false;
  bool sawReleaseEvidenceSealWrite = false;
  bool sawReleaseEvidenceSealAggregate = false;
  for (const UnicodeString &line : releaseEvidenceSealResult.Lines) {
    sawReleaseEvidenceSealStart = sawReleaseEvidenceSealStart || line == L"release-evidence-seal=start";
    sawReleaseEvidenceSealPending = sawReleaseEvidenceSealPending || line == L"release-evidence-seal=pending";
    sawReleaseEvidenceSealWrite = sawReleaseEvidenceSealWrite || line.Pos(L"release-evidence-seal-write=ok") == 1;
    sawReleaseEvidenceSealAggregate = sawReleaseEvidenceSealAggregate || line.Pos(L"aggregate-fnv64=") == 1;
  }
  assert(sawReleaseEvidenceSealStart);
  assert(sawReleaseEvidenceSealPending);
  assert(sawReleaseEvidenceSealWrite);
  assert(sawReleaseEvidenceSealAggregate);
  assert(std::filesystem::exists(releaseEvidenceSeal));

  TAppCoreResult releaseEvidenceSealRequireProof = app.Run({L"release-evidence-seal", UnicodeString(releaseEvidence.string()), L"--require-proof"});
  assert(releaseEvidenceSealRequireProof.ExitCode != 0);

  TAppCoreResult releaseWorkspaceAudit = app.Run({L"release-workspace-audit", L"--root", L"."});
  assert(releaseWorkspaceAudit.ExitCode == 0);
  bool sawReleaseWorkspaceAuditStart = false;
  bool sawReleaseWorkspaceAuditPass = false;
  bool sawReleaseWorkspaceNoRestage = false;
  bool sawReleaseWorkspaceZeroPorting = false;
  for (const UnicodeString &line : releaseWorkspaceAudit.Lines) {
    sawReleaseWorkspaceAuditStart = sawReleaseWorkspaceAuditStart || line == L"release-workspace-audit=start";
    sawReleaseWorkspaceAuditPass = sawReleaseWorkspaceAuditPass || line == L"release-workspace-audit=pass";
    sawReleaseWorkspaceNoRestage = sawReleaseWorkspaceNoRestage || line == L"workspace-policy=leave-current-working-version-open-between-passes";
    sawReleaseWorkspaceZeroPorting = sawReleaseWorkspaceZeroPorting || line == L"porting-source-files-left=0";
  }
  assert(sawReleaseWorkspaceAuditStart);
  assert(sawReleaseWorkspaceAuditPass);
  assert(sawReleaseWorkspaceNoRestage);
  assert(sawReleaseWorkspaceZeroPorting);

  const std::filesystem::path releaseWorkspaceAuditPath = std::filesystem::temp_directory_path() / "linscp-release-workspace-audit-test.txt";
  std::filesystem::remove(releaseWorkspaceAuditPath);
  TAppCoreResult releaseWorkspaceAuditWrite = app.Run({L"release-workspace-audit", L"--root", L".", L"--write", UnicodeString(releaseWorkspaceAuditPath.string())});
  assert(releaseWorkspaceAuditWrite.ExitCode == 0);
  assert(std::filesystem::exists(releaseWorkspaceAuditPath));

  const std::filesystem::path releaseHandoffPlanPath = std::filesystem::temp_directory_path() / "linscp-release-handoff-plan-test.txt";
  std::filesystem::remove(releaseHandoffPlanPath);
  TAppCoreResult releaseHandoffPlan = app.Run({L"release-handoff-plan", L"--root", L".", L"--write", UnicodeString(releaseHandoffPlanPath.string())});
  assert(releaseHandoffPlan.ExitCode == 0);
  bool sawReleaseHandoffPlanStart = false;
  bool sawReleaseHandoffPlanPass = false;
  bool sawReleaseHandoffNoRestage = false;
  bool sawReleaseHandoffZipRoot = false;
  for (const UnicodeString &line : releaseHandoffPlan.Lines) {
    sawReleaseHandoffPlanStart = sawReleaseHandoffPlanStart || line == L"release-handoff-plan=start";
    sawReleaseHandoffPlanPass = sawReleaseHandoffPlanPass || line == L"release-handoff-plan=pass";
    sawReleaseHandoffNoRestage = sawReleaseHandoffNoRestage || line == L"restage-policy=do-not-restage-unless-new-uploaded-zip-replaces-cwv";
    sawReleaseHandoffZipRoot = sawReleaseHandoffZipRoot || line == L"zip-root=archive-root";
  }
  assert(sawReleaseHandoffPlanStart);
  assert(sawReleaseHandoffPlanPass);
  assert(sawReleaseHandoffNoRestage);
  assert(sawReleaseHandoffZipRoot);
  assert(std::filesystem::exists(releaseHandoffPlanPath));

  const std::filesystem::path releasePackageAuditPath = std::filesystem::temp_directory_path() / "linscp-release-package-audit-test.txt";
  std::filesystem::remove(releasePackageAuditPath);
  TAppCoreResult releasePackageAudit = app.Run({L"release-package-audit", L"--root", L".", L"--write", UnicodeString(releasePackageAuditPath.string())});
  assert(releasePackageAudit.ExitCode == 0);
  bool sawReleasePackageAuditStart = false;
  bool sawReleasePackageAuditPass = false;
  bool sawReleasePackageNoRestage = false;
  bool sawReleasePackageZeroPorting = false;
  for (const UnicodeString &line : releasePackageAudit.Lines) {
    sawReleasePackageAuditStart = sawReleasePackageAuditStart || line == L"release-package-audit=start";
    sawReleasePackageAuditPass = sawReleasePackageAuditPass || line == L"release-package-audit=pass";
    sawReleasePackageNoRestage = sawReleasePackageNoRestage || line == L"restage-policy=edit-open-cwv-only; final zip archive root must contain Makefile directly";
    sawReleasePackageZeroPorting = sawReleasePackageZeroPorting || line == L"porting-source-files-left=0";
  }
  assert(sawReleasePackageAuditStart);
  assert(sawReleasePackageAuditPass);
  assert(sawReleasePackageNoRestage);
  assert(sawReleasePackageZeroPorting);
  assert(std::filesystem::exists(releasePackageAuditPath));

  const std::filesystem::path liveEnvPath = std::filesystem::temp_directory_path() / "linscp-live-env-test.env";
  std::filesystem::remove(liveEnvPath);
  TAppCoreResult liveEnv = app.Run({L"live-test-env", L"sftp://demo@example.com/tmp", L"--write", UnicodeString(liveEnvPath.string())});
  assert(liveEnv.ExitCode == 0);
  bool sawLiveEnvStart = false;
  bool sawLiveEnvWrite = false;
  for (const UnicodeString &line : liveEnv.Lines) {
    sawLiveEnvStart = sawLiveEnvStart || line == L"live-test-env=start";
    sawLiveEnvWrite = sawLiveEnvWrite || line.Pos(L"template-write=ok") == 1;
  }
  assert(sawLiveEnvStart);
  assert(sawLiveEnvWrite);
  assert(std::filesystem::exists(liveEnvPath));


  const std::filesystem::path liveChecklistPath = std::filesystem::temp_directory_path() / "linscp-live-checklist-test.md";
  std::filesystem::remove(liveChecklistPath);
  TAppCoreResult liveChecklist = app.Run({L"live-test-checklist", L"sftp://demo@example.com/tmp", L"--write", UnicodeString(liveChecklistPath.string())});
  assert(liveChecklist.ExitCode == 0);
  bool sawLiveChecklistStart = false;
  bool sawLiveChecklistWrite = false;
  bool sawLiveChecklistBundleStep = false;
  for (const UnicodeString &line : liveChecklist.Lines) {
    sawLiveChecklistStart = sawLiveChecklistStart || line == L"live-test-checklist=start";
    sawLiveChecklistWrite = sawLiveChecklistWrite || line.Pos(L"checklist-write=ok") == 1;
    sawLiveChecklistBundleStep = sawLiveChecklistBundleStep || (line.Pos(L"step.04=") == 1 && line.Pos(L"live-test-bundle") > 0);
  }
  assert(sawLiveChecklistStart);
  assert(sawLiveChecklistWrite);
  assert(sawLiveChecklistBundleStep);
  assert(std::filesystem::exists(liveChecklistPath));

  const std::filesystem::path liveStatusPath = std::filesystem::temp_directory_path() / "linscp-live-status-test.txt";
  std::filesystem::remove(liveStatusPath);
  TAppCoreResult liveStatus = app.Run({L"live-test-status", L"sftp://demo@example.com/tmp", L"--write", UnicodeString(liveStatusPath.string())});
  assert(liveStatus.ExitCode == 0);
  bool sawLiveStatusStart = false;
  bool sawLiveStatusWrite = false;
  bool sawLiveStatusNotProven = false;
  for (const UnicodeString &line : liveStatus.Lines) {
    sawLiveStatusStart = sawLiveStatusStart || line == L"live-test-status=start";
    sawLiveStatusWrite = sawLiveStatusWrite || line.Pos(L"status-write=ok") == 1;
    sawLiveStatusNotProven = sawLiveStatusNotProven || line == L"live-proof-state=not-live-proven-yet";
  }
  assert(sawLiveStatusStart);
  assert(sawLiveStatusWrite);
  assert(sawLiveStatusNotProven);
  assert(std::filesystem::exists(liveStatusPath));

  TAppCoreResult skeleton = app.Run({L"--skeleton-status"});
  assert(skeleton.ExitCode == 0);
  bool sawSkeleton = false;
  bool sawDocsRemoved = false;
  for (const UnicodeString &line : skeleton.Lines) {
    sawSkeleton = sawSkeleton || line == L"skeleton-status=working-linux-skeleton";
    sawDocsRemoved = sawDocsRemoved || line == L"docs-status=old-help-docs-removed-rewrite-required";
  }
  assert(sawSkeleton);
  assert(sawDocsRemoved);

  TAppCoreResult storeStatus = app.Run({L"--store-status"});
  assert(storeStatus.ExitCode == 0);
  bool sawStore = false;
  bool sawSchema = false;
  for (const UnicodeString &line : storeStatus.Lines) {
    sawStore = sawStore || line == L"store=sqlite+ini-layered";
    sawSchema = sawSchema || line == L"schema-auto-create=true";
  }
  assert(sawStore);
  assert(sawSchema);

  TAppCoreResult storeInit = app.Run({L"store-init"});
  assert(storeInit.ExitCode == 0);
  bool sawStoreInit = false;
  for (const UnicodeString &line : storeInit.Lines) {
    sawStoreInit = sawStoreInit || line == L"store-init=ok";
  }
  assert(sawStoreInit);

  TAppCoreResult sessionSave = app.Run({L"session-save", L"Unit", L"sftp://unit@example.com/tmp", L"--identity", L"/tmp/unit.key"});
  assert(sessionSave.ExitCode == 0);
  TAppCoreResult sessionList = app.Run({L"session-list"});
  assert(sessionList.ExitCode == 0);
  bool sawUnit = false;
  for (const UnicodeString &line : sessionList.Lines) {
    sawUnit = sawUnit || line.Pos(L"session=Unit|sftp|example.com|unit|/tmp") == 1;
  }
  assert(sawUnit);

  TAppCoreResult sessionDiff = app.Run({L"session-diff", L"sftp://unit@example.com/tmp", L"sftp://unit@example.com:2222/var", L"--show-equal"});
  assert(sessionDiff.ExitCode == 0);
  bool sawSessionDiffPort = false;
  bool sawSessionDiffSameSite = false;
  for (const UnicodeString &line : sessionDiff.Lines) {
    sawSessionDiffPort = sawSessionDiffPort || line.Pos(L"session-diff-field=port|state=different") == 1;
    sawSessionDiffSameSite = sawSessionDiffSameSite || line == L"session-diff-same-site=No";
  }
  assert(sawSessionDiffPort);
  assert(sawSessionDiffSameSite);

  TAppCoreResult sessionLogPreview = app.Run({L"session-log-preview", L"--action", L"chmod", L"--file", L"/srv/app.sh", L"--rights", L"0755", L"--recursive"});
  assert(sessionLogPreview.ExitCode == 0);
  bool sawSessionLogXml = false;
  bool sawSessionLogPerms = false;
  for (const UnicodeString &line : sessionLogPreview.Lines) {
    sawSessionLogXml = sawSessionLogXml || line.Pos(L"session-log-xml=  <chmod recursive=\"true\">") == 1;
    sawSessionLogPerms = sawSessionLogPerms || line.Pos(L"session-log-xml=    <permissions value=\"0755\" />") == 1;
  }
  assert(sawSessionLogXml);
  assert(sawSessionLogPerms);

  TAppCoreResult siteRename = app.Run({L"site-rename", L"Unit", L"Sites/Unit"});
  assert(siteRename.ExitCode == 0);
  bool sawSiteRename = false;
  for (const UnicodeString &line : siteRename.Lines) {
    sawSiteRename = sawSiteRename || line == L"renamed=Yes";
  }
  assert(sawSiteRename);

  TAppCoreResult siteExport = app.Run({L"site-export", L"build/test-sites.ini"});
  assert(siteExport.ExitCode == 0);
  bool sawSiteExport = false;
  for (const UnicodeString &line : siteExport.Lines) {
    sawSiteExport = sawSiteExport || line.Pos(L"site-exported=build/test-sites.ini") == 1;
  }
  assert(sawSiteExport);

  TAppCoreResult siteDelete = app.Run({L"site-delete", L"Sites/Unit"});
  assert(siteDelete.ExitCode == 0);
  bool sawSiteDelete = false;
  for (const UnicodeString &line : siteDelete.Lines) {
    sawSiteDelete = sawSiteDelete || line == L"deleted=Yes";
  }
  assert(sawSiteDelete);

  const std::filesystem::path importSites = std::filesystem::temp_directory_path() / "linscp-appcore-import-sites.ini";
  {
    std::ofstream out(importSites);
    out << "[Sessions\\AppImported]\n";
    out << "Protocol=1\n";
    out << "HostName=scp.example.com\n";
    out << "UserName=ops\n";
    out << "RemoteDirectory=/opt/app\n";
  }
  TAppCoreResult siteImport = app.Run({L"site-import", UTF8ToString(ByteString(importSites.generic_string()))});
  assert(siteImport.ExitCode == 0);
  bool sawSiteImport = false;
  for (const UnicodeString &line : siteImport.Lines) {
    sawSiteImport = sawSiteImport || line == L"site-imported=1";
  }
  assert(sawSiteImport);
  TAppCoreResult importedList = app.Run({L"session-list"});
  bool sawImportedSite = false;
  for (const UnicodeString &line : importedList.Lines) {
    sawImportedSite = sawImportedSite || line.Pos(L"session=AppImported|scp|scp.example.com|ops|/opt/app") == 1;
  }
  assert(sawImportedSite);
  std::filesystem::remove(importSites);

  TAppCoreResult settingSet = app.Run({L"setting-set", L"ui.theme", L"system"});
  assert(settingSet.ExitCode == 0);
  TAppCoreResult settingGet = app.Run({L"setting-get", L"ui.theme"});
  assert(settingGet.ExitCode == 0);
  bool sawSettingValue = false;
  for (const UnicodeString &line : settingGet.Lines) {
    sawSettingValue = sawSettingValue || line == L"setting-value=system";
  }
  assert(sawSettingValue);
  TAppCoreResult settingList = app.Run({L"setting-list"});
  assert(settingList.ExitCode == 0);
  bool sawSettingRow = false;
  for (const UnicodeString &line : settingList.Lines) {
    sawSettingRow = sawSettingRow || line.Pos(L"setting=ui.theme|system") == 1;
  }
  assert(sawSettingRow);
  TAppCoreResult settingDelete = app.Run({L"setting-delete", L"ui.theme"});
  assert(settingDelete.ExitCode == 0);


  TAppCoreResult queueAdd = app.Run({L"queue-add", L"upload", L"sftp://demo@example.com/tmp", L"config.ini", L"config.ini", L"--recursive", L"--resume", L"--preserve-times", L"--skip-existing", L"--dry-run"});
  assert(queueAdd.ExitCode == 0);
  UnicodeString queueId;
  bool sawQueueAdded = false;
  for (const UnicodeString &line : queueAdd.Lines) {
    if (line.Pos(L"queue-added=") == 1) {
      queueId = line.SubString(13, line.Length());
      sawQueueAdded = true;
    }
  }
  assert(sawQueueAdded);
  TAppCoreResult queueList = app.Run({L"queue-list"});
  assert(queueList.ExitCode == 0);
  bool sawQueuedUpload = false;
  for (const UnicodeString &line : queueList.Lines) {
    sawQueuedUpload = sawQueuedUpload || (line.Pos(L"queue=") == 1 && line.Pos(L"|upload|") > 0 && line.Pos(L"|conflict=skip-existing") > 0);
  }
  assert(sawQueuedUpload);
  TAppCoreResult queuePause = app.Run({L"queue-pause", queueId});
  assert(queuePause.ExitCode == 0);
  bool sawQueuePaused = false;
  for (const UnicodeString &line : queuePause.Lines) {
    sawQueuePaused = sawQueuePaused || line == L"queue-state=paused";
  }
  assert(sawQueuePaused);
  TAppCoreResult queueRunAllPaused = app.Run({L"queue-run", L"--all", L"--dry-run"});
  assert(queueRunAllPaused.ExitCode == 0);
  bool sawPausedSkipped = false;
  for (const UnicodeString &line : queueRunAllPaused.Lines) {
    sawPausedSkipped = sawPausedSkipped || line == L"queue-run-count=0";
  }
  assert(sawPausedSkipped);
  TAppCoreResult queueResume = app.Run({L"queue-resume", queueId});
  assert(queueResume.ExitCode == 0);
  bool sawQueueResumed = false;
  for (const UnicodeString &line : queueResume.Lines) {
    sawQueueResumed = sawQueueResumed || line == L"queue-state=queued";
  }
  assert(sawQueueResumed);
  TAppCoreResult queueRun = app.Run({L"queue-run", queueId, L"--dry-run"});
  assert(queueRun.ExitCode == 0);
  bool sawQueueRun = false;
  bool sawQueueOutputTransfer = false;
  for (const UnicodeString &line : queueRun.Lines) {
    sawQueueRun = sawQueueRun || line == L"queue-run-state=done";
    sawQueueOutputTransfer = sawQueueOutputTransfer || (line.Pos(L"queue-output=transfer-direction=upload") == 1);
  }
  assert(sawQueueRun);
  assert(sawQueueOutputTransfer);
  TAppCoreResult queueRetry = app.Run({L"queue-retry", queueId});
  assert(queueRetry.ExitCode == 0);
  bool sawQueueRetry = false;
  for (const UnicodeString &line : queueRetry.Lines) {
    sawQueueRetry = sawQueueRetry || line == L"queue-state=queued";
  }
  assert(sawQueueRetry);
  TAppCoreResult queueCancel = app.Run({L"queue-cancel", queueId});
  assert(queueCancel.ExitCode == 0);
  bool sawQueueCancelled = false;
  for (const UnicodeString &line : queueCancel.Lines) {
    sawQueueCancelled = sawQueueCancelled || line == L"queue-state=cancelled";
  }
  assert(sawQueueCancelled);
  TAppCoreResult queueClear = app.Run({L"queue-clear", L"--finished"});
  assert(queueClear.ExitCode == 0);

  TAppCoreResult verifyDryRun = app.Run({L"upload", L"sftp://demo@example.com/tmp", L"config.ini", L"config.ini", L"--dry-run", L"--verify-checksum", L"--algo", L"sha256"});
  assert(verifyDryRun.ExitCode == 0);
  bool sawVerifyPlanned = false;
  for (const UnicodeString &line : verifyDryRun.Lines) {
    sawVerifyPlanned = sawVerifyPlanned || line == L"transfer-verify-state=planned";
  }
  assert(sawVerifyPlanned);

  std::filesystem::create_directories("build/sync-local/alpha");
  {
    std::ofstream syncFile("build/sync-local/alpha/file.txt", std::ios::binary);
    syncFile << "sync fixture";
  }
  TAppCoreResult recursiveSync = app.Run({L"synchronize", L"sftp://demo@example.com/tmp", L"build/sync-local", L"/tmp", L"--dry-run", L"--direction", L"upload", L"--queue", L"--recursive", L"--run-queue"});
  assert(recursiveSync.ExitCode == 0);
  bool sawRecursiveDepth = false;
  bool sawQueuedDir = false;
  bool sawRunQueued = false;
  bool sawRunOutput = false;
  for (const UnicodeString &line : recursiveSync.Lines) {
    sawRecursiveDepth = sawRecursiveDepth || line == L"sync-depth=recursive-queue-capable";
    sawQueuedDir = sawQueuedDir || line.Pos(L"sync-note=queued-recursive-directory-upload=alpha") == 1;
    sawRunQueued = sawRunQueued || line.Pos(L"sync-run-queued-count=") == 1;
    sawRunOutput = sawRunOutput || line.Pos(L"sync-run-output=queue-run-state=done") == 1;
  }
  assert(sawRecursiveDepth);
  assert(sawQueuedDir);
  assert(sawRunQueued);
  assert(sawRunOutput);

  std::filesystem::create_directories("build/sync-mask");
  {
    std::ofstream keepFile("build/sync-mask/file.keep", std::ios::binary);
    keepFile << "keep";
    std::ofstream skipFile("build/sync-mask/skip.tmp", std::ios::binary);
    skipFile << "skip";
  }
  TAppCoreResult maskedSync = app.Run({L"synchronize", L"sftp://demo@example.com/tmp", L"build/sync-mask", L"/tmp", L"--dry-run", L"--direction", L"upload", L"--include", L"*.keep", L"--exclude", L"*.bak;cache/"});
  assert(maskedSync.ExitCode == 0);
  bool sawIncludeMask = false;
  bool sawExcludeMask = false;
  bool sawLocalFiltered = false;
  bool sawMaskedUpload = false;
  for (const UnicodeString &line : maskedSync.Lines) {
    sawIncludeMask = sawIncludeMask || line == L"sync-include-mask=*.keep";
    sawExcludeMask = sawExcludeMask || line == L"sync-exclude-mask=*.bak;cache/";
    sawLocalFiltered = sawLocalFiltered || line == L"sync-filtered-local-count=1";
    sawMaskedUpload = sawMaskedUpload || line.Pos(L"sync-action=upload-new|file|file.keep") == 1;
  }
  assert(sawIncludeMask);
  assert(sawExcludeMask);
  assert(sawLocalFiltered);
  assert(sawMaskedUpload);

  TAppCoreResult uploadMirrorDelete = app.Run({L"synchronize", L"sftp://demo@example.com/tmp", L"build/sync-local", L"/tmp", L"--dry-run", L"--direction", L"upload", L"--delete", L"--run-queue", L"--recursive"});
  assert(uploadMirrorDelete.ExitCode == 0);
  bool sawRemoteDeleteEnabled = false;
  bool sawRemoteDeleteOutput = false;
  for (const UnicodeString &line : uploadMirrorDelete.Lines) {
    sawRemoteDeleteEnabled = sawRemoteDeleteEnabled || line == L"sync-delete-execution=enabled";
    sawRemoteDeleteOutput = sawRemoteDeleteOutput || line.Pos(L"sync-delete-output=remote-action=delete") == 1;
  }
  assert(sawRemoteDeleteEnabled);
  assert(sawRemoteDeleteOutput);

  TAppCoreResult downloadMirrorDelete = app.Run({L"synchronize", L"sftp://demo@example.com/tmp", L"build/sync-local", L"/tmp", L"--dry-run", L"--direction", L"download", L"--delete", L"--run-queue", L"--recursive"});
  assert(downloadMirrorDelete.ExitCode == 0);
  bool sawLocalTrashDryRun = false;
  for (const UnicodeString &line : downloadMirrorDelete.Lines) {
    sawLocalTrashDryRun = sawLocalTrashDryRun || line.Pos(L"sync-delete-executed=local-trash-dry-run|") == 1;
  }
  assert(sawLocalTrashDryRun);

  TAppCoreResult selfTest = app.Run({L"--self-test"});
  assert(selfTest.ExitCode == 0);
  bool sawSelfTestPass = false;
  for (const UnicodeString &line : selfTest.Lines) {
    sawSelfTestPass = sawSelfTestPass || line == L"self-test=pass";
  }
  assert(sawSelfTestPass);

  TAppCoreResult hostFingerprint = app.Run({L"host-fingerprint", L"sftp://demo@example.com", L"--dry-run", L"--known-hosts", L"/tmp/linscp-known-hosts"});
  assert(hostFingerprint.ExitCode == 0);
  bool sawFingerprintDryRun = false;
  bool sawFingerprintDependency = false;
  for (const UnicodeString &line : hostFingerprint.Lines) {
    sawFingerprintDryRun = sawFingerprintDryRun || line == L"state=queued-model-host-fingerprint-scan";
    sawFingerprintDependency = sawFingerprintDependency || line.Pos(L"dependency=ssh-keyscan+ssh-keygen") == 1;
  }
  assert(sawFingerprintDryRun);
  assert(sawFingerprintDependency);

  TAppCoreResult hostAccept = app.Run({L"host-accept", L"sftp://demo@example.com", L"--dry-run", L"--known-hosts", L"/tmp/linscp-known-hosts"});
  assert(hostAccept.ExitCode == 0);
  bool sawHostAcceptDryRun = false;
  bool sawHostAcceptTarget = false;
  for (const UnicodeString &line : hostAccept.Lines) {
    sawHostAcceptDryRun = sawHostAcceptDryRun || line == L"state=queued-model-host-key-accept";
    sawHostAcceptTarget = sawHostAcceptTarget || line == L"known-hosts-target=/tmp/linscp-known-hosts";
  }
  assert(sawHostAcceptDryRun);
  assert(sawHostAcceptTarget);

  TAppCoreResult open = app.Run({L"open", L"sftp://demo@example.com", L"--dry-run", L"--list", L"--host-key-policy", L"strict", L"--known-hosts", L"/tmp/linscp-known-hosts"});
  assert(open.ExitCode == 0);
  bool sawHost = false;
  bool sawProtocol = false;
  bool sawRemoteEntry = false;
  bool sawRemotePath = false;
  bool sawHostKeyPolicy = false;
  bool sawKnownHosts = false;
  for (const UnicodeString &line : open.Lines) {
    sawHost = sawHost || line == L"host=example.com";
    sawProtocol = sawProtocol || line == L"protocol=sftp";
    sawRemoteEntry = sawRemoteEntry || line.Pos(L"remote-entry=") == 1;
    sawRemotePath = sawRemotePath || line == L"remote-path=/";
    sawHostKeyPolicy = sawHostKeyPolicy || line == L"host-key-policy=strict";
    sawKnownHosts = sawKnownHosts || line == L"known-hosts=/tmp/linscp-known-hosts";
  }
  assert(sawHost);
  assert(sawProtocol);
  assert(sawRemoteEntry);
  assert(sawRemotePath);
  assert(sawHostKeyPolicy);
  assert(sawKnownHosts);

  TAppCoreResult uploadDryRun = app.Run({L"upload", L"sftp://demo@example.com/tmp", L"config.ini", L"config.ini", L"--dry-run", L"--resume", L"--preserve-times", L"--skip-existing"});
  assert(uploadDryRun.ExitCode == 0);
  bool sawUploadState = false;
  bool sawUploadResume = false;
  bool sawUploadPreserve = false;
  bool sawConflictPolicy = false;
  bool sawTransferBytes = false;
  bool sawTransferProgress = false;
  for (const UnicodeString &line : uploadDryRun.Lines) {
    sawUploadState = sawUploadState || line == L"state=queued-model-transfer";
    sawUploadResume = sawUploadResume || line == L"resume=Yes";
    sawUploadPreserve = sawUploadPreserve || line == L"preserve-times=Yes";
    sawConflictPolicy = sawConflictPolicy || line == L"conflict-policy=skip-existing";
    sawTransferBytes = sawTransferBytes || line.Pos(L"transfer-total-bytes=") == 1;
    sawTransferProgress = sawTransferProgress || line.Pos(L"transfer-progress-summary=") == 1;
  }
  assert(sawUploadState);
  assert(sawUploadResume);
  assert(sawUploadPreserve);
  assert(sawConflictPolicy);
  assert(sawTransferBytes);
  assert(sawTransferProgress);

  TAppCoreResult downloadDryRun = app.Run({L"download", L"sftp://demo@example.com/tmp", L"README.remote.txt", L"build/readme.remote.txt", L"--dry-run"});
  assert(downloadDryRun.ExitCode == 0);
  bool sawDownloadState = false;
  for (const UnicodeString &line : downloadDryRun.Lines) {
    sawDownloadState = sawDownloadState || line == L"state=queued-model-transfer";
  }
  assert(sawDownloadState);

  TAppCoreResult remoteMkdirDryRun = app.Run({L"remote-mkdir", L"sftp://demo@example.com/tmp", L"new-folder", L"--dry-run"});
  assert(remoteMkdirDryRun.ExitCode == 0);
  bool sawMkdirState = false;
  for (const UnicodeString &line : remoteMkdirDryRun.Lines) {
    sawMkdirState = sawMkdirState || line == L"state=queued-model-remote-command";
  }
  assert(sawMkdirState);

  TAppCoreResult remoteDeleteDryRun = app.Run({L"remote-delete", L"sftp://demo@example.com/tmp", L"old-file.txt", L"--dry-run"});
  assert(remoteDeleteDryRun.ExitCode == 0);
  bool sawDeleteOperation = false;
  for (const UnicodeString &line : remoteDeleteDryRun.Lines) {
    sawDeleteOperation = sawDeleteOperation || line.Pos(L"operation=SFTP rm") == 1;
  }
  assert(sawDeleteOperation);


  TAppCoreResult remoteRecursiveDeleteDryRun = app.Run({L"remote-delete", L"sftp://demo@example.com/tmp", L"old-folder", L"--recursive", L"--dry-run"});
  assert(remoteRecursiveDeleteDryRun.ExitCode == 0);
  bool sawRecursiveDelete = false;
  for (const UnicodeString &line : remoteRecursiveDeleteDryRun.Lines) {
    sawRecursiveDelete = sawRecursiveDelete || line == L"recursive=Yes";
  }
  assert(sawRecursiveDelete);

  TAppCoreResult remoteRenameDryRun = app.Run({L"remote-rename", L"sftp://demo@example.com/tmp", L"old.txt", L"new.txt", L"--dry-run"});
  assert(remoteRenameDryRun.ExitCode == 0);
  bool sawRenameOperation = false;
  for (const UnicodeString &line : remoteRenameDryRun.Lines) {
    sawRenameOperation = sawRenameOperation || line.Pos(L"operation=SFTP rename") == 1;
  }
  assert(sawRenameOperation);

  TAppCoreResult remoteCopyDryRun = app.Run({L"remote-copy", L"sftp://demo@example.com/tmp", L"old.txt", L"copy.txt", L"--dry-run"});
  assert(remoteCopyDryRun.ExitCode == 0);
  bool sawCopyOperation = false;
  for (const UnicodeString &line : remoteCopyDryRun.Lines) {
    sawCopyOperation = sawCopyOperation || line.Pos(L"operation=SFTP copy") == 1;
  }
  assert(sawCopyOperation);

  TAppCoreResult remoteSymlinkDryRun = app.Run({L"remote-symlink", L"sftp://demo@example.com/tmp", L"target.txt", L"link.txt", L"--dry-run"});
  assert(remoteSymlinkDryRun.ExitCode == 0);
  bool sawSymlinkOperation = false;
  for (const UnicodeString &line : remoteSymlinkDryRun.Lines) {
    sawSymlinkOperation = sawSymlinkOperation || line.Pos(L"operation=SFTP symlink") == 1;
  }
  assert(sawSymlinkOperation);




  TAppCoreResult remotePropertiesDryRun = app.Run({L"remote-properties", L"sftp://demo@example.com/tmp", L"README.remote.txt", L"--dry-run"});
  assert(remotePropertiesDryRun.ExitCode == 0);
  bool sawRemotePropsState = false;
  bool sawRemotePropsFile = false;
  bool sawRemotePropsSize = false;
  for (const UnicodeString &line : remotePropertiesDryRun.Lines) {
    sawRemotePropsState = sawRemotePropsState || line == L"state=queued-model-remote-properties";
    sawRemotePropsFile = sawRemotePropsFile || line == L"remote-name=README.remote.txt";
    sawRemotePropsSize = sawRemotePropsSize || line == L"remote-size=2048";
  }
  assert(sawRemotePropsState);
  assert(sawRemotePropsFile);
  assert(sawRemotePropsSize);

  TAppCoreResult remoteChmodDryRun = app.Run({L"remote-chmod", L"sftp://demo@example.com/tmp", L"script.sh", L"755", L"--recursive", L"--dry-run"});
  assert(remoteChmodDryRun.ExitCode == 0);
  bool sawChmodOperation = false;
  bool sawChmodMode = false;
  bool sawChmodRecursive = false;
  for (const UnicodeString &line : remoteChmodDryRun.Lines) {
    sawChmodOperation = sawChmodOperation || line.Pos(L"operation=SFTP chmod") == 1;
    sawChmodMode = sawChmodMode || line == L"chmod-mode=0755";
    sawChmodRecursive = sawChmodRecursive || line == L"recursive=Yes";
  }
  assert(sawChmodOperation);
  assert(sawChmodMode);
  assert(sawChmodRecursive);



  TAppCoreResult scpUploadDryRun = app.Run({L"upload", L"scp://demo@example.com/tmp", L"config.ini", L"config.ini", L"--dry-run", L"--preserve-times"});
  assert(scpUploadDryRun.ExitCode == 0);
  bool sawScpProtocol = false;
  bool sawScpUpload = false;
  bool sawScpPreserve = false;
  for (const UnicodeString &line : scpUploadDryRun.Lines) {
    sawScpProtocol = sawScpProtocol || line == L"protocol=scp";
    sawScpUpload = sawScpUpload || line.Pos(L"operation=SCP upload") == 1;
    sawScpPreserve = sawScpPreserve || line == L"preserve-times=Yes";
  }
  assert(sawScpProtocol);
  assert(sawScpUpload);
  assert(sawScpPreserve);

  TAppCoreResult ftpRemoteMkdirDryRun = app.Run({L"remote-mkdir", L"ftp://demo@example.com/pub", L"new-folder", L"--dry-run"});
  assert(ftpRemoteMkdirDryRun.ExitCode == 0);
  bool sawFtpMkdirOperation = false;
  for (const UnicodeString &line : ftpRemoteMkdirDryRun.Lines) {
    sawFtpMkdirOperation = sawFtpMkdirOperation || line.Pos(L"operation=FTP mkdir") == 1;
  }
  assert(sawFtpMkdirOperation);

  TAppCoreResult ftpRemoteRenameDryRun = app.Run({L"remote-rename", L"ftpes://demo@example.com/pub", L"old.txt", L"new.txt", L"--dry-run"});
  assert(ftpRemoteRenameDryRun.ExitCode == 0);
  bool sawFtpRenameOperation = false;
  for (const UnicodeString &line : ftpRemoteRenameDryRun.Lines) {
    sawFtpRenameOperation = sawFtpRenameOperation || line.Pos(L"operation=FTP rename") == 1;
  }
  assert(sawFtpRenameOperation);

  TAppCoreResult webdavOpenDryRun = app.Run({L"open", L"davs://demo@example.com/webdav", L"--dry-run", L"--list"});
  assert(webdavOpenDryRun.ExitCode == 0);
  bool sawWebDavProtocol = false;
  bool sawWebDavOperation = false;
  for (const UnicodeString &line : webdavOpenDryRun.Lines) {
    sawWebDavProtocol = sawWebDavProtocol || line == L"protocol=davs";
    sawWebDavOperation = sawWebDavOperation || line.Pos(L"log=WebDAV directory model read") == 1;
  }
  assert(sawWebDavProtocol);
  assert(sawWebDavOperation);

  TAppCoreResult webdavUploadDryRun = app.Run({L"upload", L"davs://demo@example.com/webdav", L"config.ini", L"config.ini", L"--dry-run"});
  assert(webdavUploadDryRun.ExitCode == 0);
  bool sawWebDavUpload = false;
  for (const UnicodeString &line : webdavUploadDryRun.Lines) {
    sawWebDavUpload = sawWebDavUpload || line.Pos(L"operation=WebDAV upload") == 1;
  }
  assert(sawWebDavUpload);

  TAppCoreResult webdavRemoteRenameDryRun = app.Run({L"remote-rename", L"dav://demo@example.com/webdav", L"old.txt", L"new.txt", L"--dry-run"});
  assert(webdavRemoteRenameDryRun.ExitCode == 0);
  bool sawWebDavRename = false;
  for (const UnicodeString &line : webdavRemoteRenameDryRun.Lines) {
    sawWebDavRename = sawWebDavRename || line.Pos(L"operation=WebDAV rename") == 1;
  }
  assert(sawWebDavRename);

  TAppCoreResult webdavRemoteCopyDryRun = app.Run({L"remote-copy", L"dav://demo@example.com/webdav", L"old.txt", L"copy.txt", L"--dry-run"});
  assert(webdavRemoteCopyDryRun.ExitCode == 0);
  bool sawWebDavCopy = false;
  for (const UnicodeString &line : webdavRemoteCopyDryRun.Lines) {
    sawWebDavCopy = sawWebDavCopy || line.Pos(L"operation=WebDAV copy") == 1;
  }
  assert(sawWebDavCopy);

  TAppCoreResult s3OpenDryRun = app.Run({L"open", L"s3://demo-bucket;region=us-east-1/projects", L"--dry-run", L"--list"});
  assert(s3OpenDryRun.ExitCode == 0);
  bool sawS3Protocol = false;
  bool sawS3Region = false;
  for (const UnicodeString &line : s3OpenDryRun.Lines) {
    sawS3Protocol = sawS3Protocol || line == L"protocol=s3";
    sawS3Region = sawS3Region || line == L"s3-region=us-east-1";
  }
  assert(sawS3Protocol);
  assert(sawS3Region);

  TAppCoreResult s3UploadDryRun = app.Run({L"upload", L"s3://demo-bucket/projects", L"config.ini", L"config.ini", L"--dry-run", L"--s3-region", L"us-east-1"});
  assert(s3UploadDryRun.ExitCode == 0);
  bool sawS3Upload = false;
  for (const UnicodeString &line : s3UploadDryRun.Lines) {
    sawS3Upload = sawS3Upload || line.Pos(L"operation=S3 upload") == 1;
  }
  assert(sawS3Upload);

  TAppCoreResult s3RemoteRenameDryRun = app.Run({L"remote-rename", L"s3://demo-bucket/projects", L"old.txt", L"new.txt", L"--dry-run", L"--s3-region", L"us-east-1"});
  assert(s3RemoteRenameDryRun.ExitCode == 0);
  bool sawS3Rename = false;
  for (const UnicodeString &line : s3RemoteRenameDryRun.Lines) {
    sawS3Rename = sawS3Rename || line.Pos(L"operation=S3 rename") == 1;
  }
  assert(sawS3Rename);

  TAppCoreResult s3RemoteCopyDryRun = app.Run({L"remote-copy", L"s3://demo-bucket/projects", L"old.txt", L"copy.txt", L"--dry-run", L"--s3-region", L"us-east-1"});
  assert(s3RemoteCopyDryRun.ExitCode == 0);
  bool sawS3Copy = false;
  for (const UnicodeString &line : s3RemoteCopyDryRun.Lines) {
    sawS3Copy = sawS3Copy || line.Pos(L"operation=S3 copy") == 1;
  }
  assert(sawS3Copy);

  TAppCoreResult remoteExecDryRun = app.Run({L"remote-exec", L"sftp://demo@example.com/tmp", L"uname -a", L"--dry-run"});
  assert(remoteExecDryRun.ExitCode == 0);
  bool sawRemoteExec = false;
  for (const UnicodeString &line : remoteExecDryRun.Lines) {
    sawRemoteExec = sawRemoteExec || line == L"remote-action=exec";
  }
  assert(sawRemoteExec);

  TAppCoreResult remoteTerminalDryRun = app.Run({L"remote-terminal", L"sftp://demo@example.com/tmp", L"--dry-run", L"--terminal", L"xterm"});
  assert(remoteTerminalDryRun.ExitCode == 0);
  bool sawRemoteTerminal = false;
  bool sawRemoteTerminalState = false;
  bool sawRemoteTerminalLaunch = false;
  for (const UnicodeString &line : remoteTerminalDryRun.Lines) {
    sawRemoteTerminal = sawRemoteTerminal || line == L"remote-action=terminal";
    sawRemoteTerminalState = sawRemoteTerminalState || line == L"state=queued-model-remote-terminal";
    sawRemoteTerminalLaunch = sawRemoteTerminalLaunch || line.Pos(L"terminal-launch=") == 1;
  }
  assert(sawRemoteTerminal);
  assert(sawRemoteTerminalState);
  assert(sawRemoteTerminalLaunch);

  TAppCoreResult sessionTerminalDryRun = app.Run({L"session-terminal", L"AppImported", L"--dry-run", L"--terminal", L"xterm"});
  assert(sessionTerminalDryRun.ExitCode == 0);
  bool sawSessionTerminal = false;
  for (const UnicodeString &line : sessionTerminalDryRun.Lines) {
    sawSessionTerminal = sawSessionTerminal || line == L"session-terminal=AppImported";
  }
  assert(sawSessionTerminal);

  TAppCoreResult localList = app.Run({L"local-ls", L"."});
  assert(localList.ExitCode == 0);
  bool sawLocalDirectory = false;
  for (const UnicodeString &line : localList.Lines) {
    sawLocalDirectory = sawLocalDirectory || line.Pos(L"local-directory=") == 1;
  }
  assert(sawLocalDirectory);

  TAppCoreResult localFind = app.Run({L"local-find", L".", L"*.ini", L"--max-results", L"5"});
  assert(localFind.ExitCode == 0);
  bool sawLocalFindMatch = false;
  for (const UnicodeString &line : localFind.Lines) {
    sawLocalFindMatch = sawLocalFindMatch || line.Pos(L"local-match=file|") == 1;
  }
  assert(sawLocalFindMatch);

  TAppCoreResult remotePathPreview = app.Run({L"remote-path-preview", L"--base", L"/var/www", L"../logs/app.log", L"./html/index.html", L"/.hidden", L"--compare", L"/var/logs/app.log", L"--max-len", L"18"});
  assert(remotePathPreview.ExitCode == 0);
  bool sawRemotePathStart = false;
  bool sawRemotePathAbsolute = false;
  bool sawRemotePathName = false;
  bool sawRemotePathHidden = false;
  bool sawRemotePathSameCompare = false;
  for (const UnicodeString &line : remotePathPreview.Lines) {
    sawRemotePathStart = sawRemotePathStart || line == L"remote-path-preview=start";
    sawRemotePathAbsolute = sawRemotePathAbsolute || line == L"remote-path-absolute=/var/logs/app.log";
    sawRemotePathName = sawRemotePathName || line == L"remote-path-file-name=app.log";
    sawRemotePathHidden = sawRemotePathHidden || line == L"remote-path-hidden=Yes";
    sawRemotePathSameCompare = sawRemotePathSameCompare || line == L"remote-path-same-as-compare=Yes";
  }
  assert(sawRemotePathStart);
  assert(sawRemotePathAbsolute);
  assert(sawRemotePathName);
  assert(sawRemotePathHidden);
  assert(sawRemotePathSameCompare);

  TAppCoreResult copyParamPreview = app.Run({L"copy-param-preview", L"--transfer", L"automatic", L"--filemask", L"*.cpp|*.tmp", L"--speed-limit", L"256K", L"--resume-threshold", L"64K", L"--sample", L"src/app/AppCore.cpp", L"--sample", L"scratch.tmp"});
  assert(copyParamPreview.ExitCode == 0);
  bool sawCopyParamMode = false;
  bool sawCopyParamArgs = false;
  bool sawCopyParamAllowed = false;
  bool sawCopyParamRejected = false;
  bool sawCopyParamAscii = false;
  for (const UnicodeString &line : copyParamPreview.Lines) {
    sawCopyParamMode = sawCopyParamMode || line == L"copy-param-transfer-mode=automatic";
    sawCopyParamArgs = sawCopyParamArgs || (line.Pos(L"copy-param-generated-args=") == 1 && line.Pos(L"-transfer=automatic") > 0 && line.Pos(L"-filemask=*.cpp|*.tmp") > 0);
    sawCopyParamAllowed = sawCopyParamAllowed || (line.Pos(L"copy-param-sample=file|allowed=Yes") == 1 && line.Pos(L"src/app/AppCore.cpp") > 0);
    sawCopyParamRejected = sawCopyParamRejected || (line.Pos(L"copy-param-sample=file|allowed=No") == 1 && line.Pos(L"scratch.tmp") > 0);
    sawCopyParamAscii = sawCopyParamAscii || (line.Pos(L"copy-param-sample=file|allowed=Yes") == 1 && line.Pos(L"ascii=Yes") > 0);
  }
  assert(sawCopyParamMode);
  assert(sawCopyParamArgs);
  assert(sawCopyParamAllowed);
  assert(sawCopyParamRejected);
  assert(sawCopyParamAscii);

  TAppCoreResult copyParamMap = app.Run({L"copy-param-map", L"resume"});
  assert(copyParamMap.ExitCode == 0);
  bool sawCopyParamMapStart = false;
  bool sawCopyParamMapResume = false;
  bool sawCopyParamMapOk = false;
  for (const UnicodeString &line : copyParamMap.Lines) {
    sawCopyParamMapStart = sawCopyParamMapStart || line == L"copy-param-map=start";
    sawCopyParamMapResume = sawCopyParamMapResume || (line.Pos(L"copy-param-option=ResumeSupport") == 1 && line.Pos(L"--resume") > 0);
    sawCopyParamMapOk = sawCopyParamMapOk || line == L"copy-param-map-state=ok";
  }
  assert(sawCopyParamMapStart);
  assert(sawCopyParamMapResume);
  assert(sawCopyParamMapOk);

  TAppCoreResult fileMaskTest = app.Run({L"filemask-test", L"*.cpp|*.tmp", L"src/app/AppCore.cpp", L"scratch.tmp", L"docs/", L"--recursive-include"});
  assert(fileMaskTest.ExitCode == 0);
  bool sawFileMaskAccepted = false;
  bool sawFileMaskRejected = false;
  bool sawFileMaskDir = false;
  for (const UnicodeString &line : fileMaskTest.Lines) {
    sawFileMaskAccepted = sawFileMaskAccepted || (line.Pos(L"filemask-target=file|match=Yes") == 1 && line.Pos(L"src/app/AppCore.cpp") > 0);
    sawFileMaskRejected = sawFileMaskRejected || (line.Pos(L"filemask-target=file|match=No") == 1 && line.Pos(L"scratch.tmp") > 0);
    sawFileMaskDir = sawFileMaskDir || (line.Pos(L"filemask-target=dir|") == 1 && line.Pos(L"docs/") > 0);
  }
  assert(sawFileMaskAccepted);
  assert(sawFileMaskRejected);
  assert(sawFileMaskDir);

  TAppCoreResult fileMaskMap = app.Run({L"filemask-map", L"exclude"});
  assert(fileMaskMap.ExitCode == 0);
  bool sawFileMaskMapStart = false;
  bool sawFileMaskMapExclude = false;
  bool sawFileMaskMapOk = false;
  for (const UnicodeString &line : fileMaskMap.Lines) {
    sawFileMaskMapStart = sawFileMaskMapStart || line == L"filemask-map=start";
    sawFileMaskMapExclude = sawFileMaskMapExclude || (line.Pos(L"filemask-option=ExcludeMask") == 1 && line.Pos(L"--exclude") > 0);
    sawFileMaskMapOk = sawFileMaskMapOk || line == L"filemask-map-state=ok";
  }
  assert(sawFileMaskMapStart);
  assert(sawFileMaskMapExclude);
  assert(sawFileMaskMapOk);

  TAppCoreResult remoteFileMap = app.Run({L"remote-file-map", L"symlink"});
  assert(remoteFileMap.ExitCode == 0);
  bool sawRemoteFileMapStart = false;
  bool sawRemoteFileMapSymlink = false;
  bool sawRemoteFileMapOk = false;
  for (const UnicodeString &line : remoteFileMap.Lines) {
    sawRemoteFileMapStart = sawRemoteFileMapStart || line == L"remote-file-map=start";
    sawRemoteFileMapSymlink = sawRemoteFileMapSymlink || line.Pos(L"remote-file-map-row=Symlink|") == 1;
    sawRemoteFileMapOk = sawRemoteFileMapOk || line == L"remote-file-map-state=ok";
  }
  assert(sawRemoteFileMapStart);
  assert(sawRemoteFileMapSymlink);
  assert(sawRemoteFileMapOk);

  TAppCoreResult generatedUrl = app.Run({L"generate-url", L"sftp://demo@example.com/tmp", L"/tmp/readme.txt", L"--markdown", L"--shell"});
  assert(generatedUrl.ExitCode == 0);
  bool sawGeneratedUrl = false;
  bool sawGeneratedMarkdown = false;
  bool sawGeneratedShell = false;
  for (const UnicodeString &line : generatedUrl.Lines) {
    sawGeneratedUrl = sawGeneratedUrl || line == L"generated-url=sftp://demo@example.com/tmp/readme.txt";
    sawGeneratedMarkdown = sawGeneratedMarkdown || line.Pos(L"generated-url-markdown=[Open in LinSCP]") == 1;
    sawGeneratedShell = sawGeneratedShell || line.Pos(L"generated-url-shell=./linscp open") == 1;
  }
  assert(sawGeneratedUrl);
  assert(sawGeneratedMarkdown);
  assert(sawGeneratedShell);

  TAppCoreResult sessionGeneratedUrl = app.Run({L"session-generate-url", L"AppImported", L"/opt/app/config.ini"});
  assert(sessionGeneratedUrl.ExitCode == 0);
  bool sawSessionGeneratedUrl = false;
  for (const UnicodeString &line : sessionGeneratedUrl.Lines) {
    sawSessionGeneratedUrl = sawSessionGeneratedUrl || line == L"generated-url=scp://ops@scp.example.com/opt/app/config.ini";
  }
  assert(sawSessionGeneratedUrl);


  TAppCoreResult progressPreview = app.Run({L"progress-preview", L"--file", L"build/big.bin", L"--size", L"1M", L"--chunk", L"256K", L"--speed-limit", L"512K", L"--resume", L"128K", L"--operation", L"copy", L"--direction", L"download"});
  assert(progressPreview.ExitCode == 0);
  bool sawProgressStart = false;
  bool sawProgressStep = false;
  bool sawProgressCompleted = false;
  for (const UnicodeString &line : progressPreview.Lines) {
    sawProgressStart = sawProgressStart || line == L"progress-preview=start";
    sawProgressStep = sawProgressStep || (line.Pos(L"progress-step=") == 1 && line.Pos(L"|percent=") > 0 && line.Pos(L"|eta=") > 0);
    sawProgressCompleted = sawProgressCompleted || line == L"progress-state=completed-model";
  }
  assert(sawProgressStart);
  assert(sawProgressStep);
  assert(sawProgressCompleted);

  TAppCoreResult progressStatePreview = app.Run({L"progress-state-preview", L"--operation", L"copy", L"--file", L"build/big.bin", L"--size", L"1M", L"--transferred", L"512K", L"--cancel", L"file", L"--batch-overwrite", L"all", L"--skip-to-all", L"--persist-roundtrip"});
  assert(progressStatePreview.ExitCode == 0);
  bool sawProgressStateStart = false;
  bool sawProgressStateCancel = false;
  bool sawProgressStateBatch = false;
  bool sawProgressStateRoundtrip = false;
  for (const UnicodeString &line : progressStatePreview.Lines) {
    sawProgressStateStart = sawProgressStateStart || line == L"progress-state-preview=start";
    sawProgressStateCancel = sawProgressStateCancel || line == L"progress-state-cancel=cancel-file";
    sawProgressStateBatch = sawProgressStateBatch || line == L"progress-state-batch-overwrite=all";
    sawProgressStateRoundtrip = sawProgressStateRoundtrip || line == L"progress-state-persist-roundtrip=Yes";
  }
  assert(sawProgressStateStart);
  assert(sawProgressStateCancel);
  assert(sawProgressStateBatch);
  assert(sawProgressStateRoundtrip);


  TAppCoreResult fileBufferPreview = app.Run({L"file-buffer-preview", L"--text", L"\\xEF\\xBB\\xBFone\\r\\ntwo\\r\\n\\x1A", L"--from", L"crlf", L"--to", L"lf", L"--remove-bom", L"--remove-ctrl-z", L"--chunk", L"6"});
  assert(fileBufferPreview.ExitCode == 0);
  bool sawFileBufferStart = false;
  bool sawFileBufferBom = false;
  bool sawFileBufferOutput = false;
  bool sawFileBufferPreviewDone = false;
  for (const UnicodeString &line : fileBufferPreview.Lines) {
    sawFileBufferStart = sawFileBufferStart || line == L"file-buffer-preview=start";
    sawFileBufferBom = sawFileBufferBom || line == L"file-buffer-remove-bom=Yes";
    sawFileBufferOutput = sawFileBufferOutput || line == L"file-buffer-output-preview=one\\ntwo\\n";
    sawFileBufferPreviewDone = sawFileBufferPreviewDone || line == L"file-buffer-preview=done";
  }
  assert(sawFileBufferStart);
  assert(sawFileBufferBom);
  assert(sawFileBufferOutput);
  assert(sawFileBufferPreviewDone);


  TAppCoreResult remoteFilePreview = app.Run({L"remote-file-preview", L"/var/www/.env", L"--size", L"640", L"--rights", L"0600", L"--owner", L"www-data", L"--group", L"www-data", L"--duplicate"});
  assert(remoteFilePreview.ExitCode == 0);
  bool sawRemoteFilePreviewStart = false;
  bool sawRemoteFileHidden = false;
  bool sawRemoteFileRights = false;
  bool sawRemoteFileDuplicate = false;
  for (const UnicodeString &line : remoteFilePreview.Lines) {
    sawRemoteFilePreviewStart = sawRemoteFilePreviewStart || line == L"remote-file-preview=start";
    sawRemoteFileHidden = sawRemoteFileHidden || line == L"remote-file-hidden=Yes";
    sawRemoteFileRights = sawRemoteFileRights || line == L"remote-file-rights-octal=0600";
    sawRemoteFileDuplicate = sawRemoteFileDuplicate || line == L"remote-file-duplicate-standalone=Yes";
  }
  assert(sawRemoteFilePreviewStart);
  assert(sawRemoteFileHidden);
  assert(sawRemoteFileRights);
  assert(sawRemoteFileDuplicate);

  TAppCoreResult protocolCaps = app.Run({L"protocol-capabilities", L"sftp", L"s3"});
  assert(protocolCaps.ExitCode == 0);
  bool sawProtocolCapsStart = false;
  bool sawSftpIdentity = false;
  bool sawSftpChecksum = false;
  bool sawProtocolS3Region = false;
  bool sawS3NoShell = false;
  for (const UnicodeString &line : protocolCaps.Lines) {
    sawProtocolCapsStart = sawProtocolCapsStart || line == L"protocol-capabilities=start";
    sawSftpIdentity = sawSftpIdentity || line == L"protocol-supports-identity-file=Yes";
    sawSftpChecksum = sawSftpChecksum || line == L"protocol-supports-checksum=Yes";
    sawProtocolS3Region = sawProtocolS3Region || line == L"protocol-supports-s3-region=Yes";
    sawS3NoShell = sawS3NoShell || line == L"protocol-supports-shell=No";
  }
  assert(sawProtocolCapsStart);
  assert(sawSftpIdentity);
  assert(sawSftpChecksum);
  assert(sawProtocolS3Region);
  assert(sawS3NoShell);

  TAppCoreResult urlPreview = app.Run({L"url-preview", L"sftp://demo@example.com:2222;fingerprint=ssh-ed25519-demo;identity=~/.ssh/id_ed25519/tmp", L"--compare", L"sftp://demo@example.com:2222/var/www"});
  assert(urlPreview.ExitCode == 0);
  bool sawUrlPreviewStart = false;
  bool sawUrlPreviewPort = false;
  bool sawUrlPreviewSameSite = false;
  for (const UnicodeString &line : urlPreview.Lines) {
    sawUrlPreviewStart = sawUrlPreviewStart || line == L"url-preview=start";
    sawUrlPreviewPort = sawUrlPreviewPort || line == L"url-preview.port=2222";
    sawUrlPreviewSameSite = sawUrlPreviewSameSite || line == L"url-preview.same-site=Yes";
  }
  assert(sawUrlPreviewStart);
  assert(sawUrlPreviewPort);
  assert(sawUrlPreviewSameSite);

  TAppCoreResult compatMap = app.Run({L"compat-map", L"putty"});
  assert(compatMap.ExitCode == 0);
  bool sawCompatMapStart = false;
  bool sawCompatMapPutty = false;
  bool sawCompatMapNoPort = false;
  bool sawCompatMapState = false;
  for (const UnicodeString &line : compatMap.Lines) {
    sawCompatMapStart = sawCompatMapStart || line == L"compat-map=start";
    sawCompatMapPutty = sawCompatMapPutty || line == L"compat-command=putty";
    sawCompatMapNoPort = sawCompatMapNoPort || line == L"compat-category=do-not-port";
    sawCompatMapState = sawCompatMapState || line == L"compat-map-state=ok";
  }
  assert(sawCompatMapStart);
  assert(sawCompatMapPutty);
  assert(sawCompatMapNoPort);
  assert(sawCompatMapState);

  TAppCoreResult compatMapMissing = app.Run({L"compat-map", L"absolutely-not-a-command"});
  assert(compatMapMissing.ExitCode == 2);

  TAppCoreResult helpMap = app.Run({L"help-map", L"synchronize"});
  assert(helpMap.ExitCode == 0);
  bool sawHelpMapStart = false;
  bool sawHelpMapSync = false;
  bool sawHelpMapNative = false;
  bool sawHelpMapState = false;
  for (const UnicodeString &line : helpMap.Lines) {
    sawHelpMapStart = sawHelpMapStart || line == L"help-map=start";
    sawHelpMapSync = sawHelpMapSync || line == L"help-key=HELP_SYNCHRONIZE";
    sawHelpMapNative = sawHelpMapNative || line == L"help-status=native";
    sawHelpMapState = sawHelpMapState || line == L"help-map-state=ok";
  }
  assert(sawHelpMapStart);
  assert(sawHelpMapSync);
  assert(sawHelpMapNative);
  assert(sawHelpMapState);

  TAppCoreResult helpMapMissing = app.Run({L"help-map", L"absolutely-not-a-help-topic"});
  assert(helpMapMissing.ExitCode == 2);

  TAppCoreResult queryPreview = app.Run({L"query-preview", L"batch", L"--answers", L"yes,no,abort", L"--batch", L"abort"});
  assert(queryPreview.ExitCode == 0);
  bool sawQueryPreviewStart = false;
  bool sawQueryBatchPolicy = false;
  bool sawQueryAnswerAbort = false;
  bool sawQueryParamFatal = false;
  bool sawQueryState = false;
  for (const UnicodeString &line : queryPreview.Lines) {
    sawQueryPreviewStart = sawQueryPreviewStart || line == L"query-preview=start";
    sawQueryBatchPolicy = sawQueryBatchPolicy || line == L"query-batch-policy=abort-on-unsafe-or-fatal-answer";
    sawQueryAnswerAbort = sawQueryAnswerAbort || line.Pos(L"query-answer=abort|") == 1;
    sawQueryParamFatal = sawQueryParamFatal || line.Pos(L"query-param=fatal-abort|") == 1;
    sawQueryState = sawQueryState || line == L"query-preview-state=ok";
  }
  assert(sawQueryPreviewStart);
  assert(sawQueryBatchPolicy);
  assert(sawQueryAnswerAbort);
  assert(sawQueryParamFatal);
  assert(sawQueryState);

  TAppCoreResult promptPreview = app.Run({L"query-preview", L"password"});
  assert(promptPreview.ExitCode == 0);
  bool sawPromptPassword = false;
  for (const UnicodeString &line : promptPreview.Lines) {
    sawPromptPassword = sawPromptPassword || line.Pos(L"prompt-kind=password|auth=Yes|password=Yes") == 1;
  }
  assert(sawPromptPassword);

  TAppCoreResult queryMissing = app.Run({L"query-preview", L"absolutely-not-a-query-policy"});
  assert(queryMissing.ExitCode == 2);


  TAppCoreResult resourceMap = app.Run({L"resource-map", L"host-key"});
  assert(resourceMap.ExitCode == 0);
  bool sawResourceStart = false;
  bool sawResourceHostKey = false;
  bool sawResourceNative = false;
  bool sawResourceState = false;
  for (const UnicodeString &line : resourceMap.Lines) {
    sawResourceStart = sawResourceStart || line == L"resource-map=start";
    sawResourceHostKey = sawResourceHostKey || line.Pos(L"resource-key=KEY_NOT_VERIFIED|") == 1;
    sawResourceNative = sawResourceNative || (line.Pos(L"resource-key=KEY_NOT_VERIFIED|") == 1 && line.Pos(L"|status=native|") > 0);
    sawResourceState = sawResourceState || line == L"resource-map-state=ok";
  }
  assert(sawResourceStart);
  assert(sawResourceHostKey);
  assert(sawResourceNative);
  assert(sawResourceState);

  TAppCoreResult resourceMapBlock = app.Run({L"resource-map", L"putty"});
  assert(resourceMapBlock.ExitCode == 0);
  bool sawPuttyBlocked = false;
  for (const UnicodeString &line : resourceMapBlock.Lines) {
    sawPuttyBlocked = sawPuttyBlocked || (line.Pos(L"resource-key=PUTTY_NO_SITES2|") == 1 && line.Pos(L"|status=do-not-port|") > 0);
  }
  assert(sawPuttyBlocked);

  TAppCoreResult resourceMapMissing = app.Run({L"resource-map", L"absolutely-not-a-resource-key"});
  assert(resourceMapMissing.ExitCode == 2);

  TAppCoreResult coreTextMap = app.Run({L"core-text-map", L"script"});
  assert(coreTextMap.ExitCode == 0);
  bool sawCoreTextRetired = false;
  bool sawCoreTextScript = false;
  for (const UnicodeString &line : coreTextMap.Lines) {
    sawCoreTextRetired = sawCoreTextRetired || line == L"resource-map-source=TextsCore retired after pass159; LinSCP owns core/script/error wording through native resource/core-text maps";
    sawCoreTextScript = sawCoreTextScript || line.Pos(L"resource-key=SCRIPT_UNKNOWN_SWITCH|") == 1 || line.Pos(L"resource-key=SCRIPT_PUT_HELP8|") == 1;
  }
  assert(sawCoreTextRetired);
  assert(sawCoreTextScript);

  TAppCoreResult rightsPreview = app.Run({L"rights-preview", L"0777", L"--dir"});
  assert(rightsPreview.ExitCode == 0);
  bool sawRightsStart = false;
  bool sawRightsOctal = false;
  bool sawRightsWorldWritable = false;
  bool sawRightsOtherWrite = false;
  bool sawRightsState = false;
  for (const UnicodeString &line : rightsPreview.Lines) {
    sawRightsStart = sawRightsStart || line == L"rights-preview=start";
    sawRightsOctal = sawRightsOctal || line == L"rights-octal=0777";
    sawRightsWorldWritable = sawRightsWorldWritable || line == L"rights-warning=world-writable";
    sawRightsOtherWrite = sawRightsOtherWrite || line == L"rights-flag=other-write|Yes";
    sawRightsState = sawRightsState || line == L"rights-preview-state=ok";
  }
  assert(sawRightsStart);
  assert(sawRightsOctal);
  assert(sawRightsWorldWritable);
  assert(sawRightsOtherWrite);
  assert(sawRightsState);

  TAppCoreResult rightsText = app.Run({L"chmod-preview", L"rwxr-xr-x", L"--read-only"});
  assert(rightsText.ExitCode == 0);
  bool sawRightsText = false;
  bool sawRightsReadOnly = false;
  for (const UnicodeString &line : rightsText.Lines) {
    sawRightsText = sawRightsText || line == L"rights-input-kind=text";
    sawRightsReadOnly = sawRightsReadOnly || line == L"rights-read-only=Yes";
  }
  assert(sawRightsText);
  assert(sawRightsReadOnly);

  TAppCoreResult sessionCaps = app.Run({L"session-capabilities", L"AppImported"});
  assert(sessionCaps.ExitCode == 0);
  bool sawSessionCapsName = false;
  bool sawSessionCapsScp = false;
  for (const UnicodeString &line : sessionCaps.Lines) {
    sawSessionCapsName = sawSessionCapsName || line == L"session-name=AppImported";
    sawSessionCapsScp = sawSessionCapsScp || line == L"protocol=scp";
  }
  assert(sawSessionCapsName);
  assert(sawSessionCapsScp);


  TAppCoreResult sessionSecurity = app.Run({L"session-security-preview", L"AppImported"});
  assert(sessionSecurity.ExitCode == 0);
  bool sawSessionSecurityStart = false;
  bool sawSessionSecurityName = false;
  bool sawSessionSecurityTransport = false;
  bool sawSessionSecurityAuth = false;
  bool sawSessionSecurityState = false;
  for (const UnicodeString &line : sessionSecurity.Lines) {
    sawSessionSecurityStart = sawSessionSecurityStart || line == L"session-security-preview=start";
    sawSessionSecurityName = sawSessionSecurityName || line == L"session-security-preview=AppImported";
    sawSessionSecurityTransport = sawSessionSecurityTransport || line == L"session-security.AppImported.transport=ssh";
    sawSessionSecurityAuth = sawSessionSecurityAuth || line == L"session-security.AppImported.auth-method=runtime-prompt-or-ssh-agent";
    sawSessionSecurityState = sawSessionSecurityState || line == L"session-security-preview=warn";
  }
  assert(sawSessionSecurityStart);
  assert(sawSessionSecurityName);
  assert(sawSessionSecurityTransport);
  assert(sawSessionSecurityAuth);
  assert(sawSessionSecurityState);

  TAppCoreResult sessionOptionMap = app.Run({L"session-option-map", L"proxy"});
  assert(sessionOptionMap.ExitCode == 0);
  bool sawSessionOptionStart = false;
  bool sawSessionOptionProxy = false;
  bool sawSessionOptionNoPort = false;
  bool sawSessionOptionState = false;
  for (const UnicodeString &line : sessionOptionMap.Lines) {
    sawSessionOptionStart = sawSessionOptionStart || line == L"session-option-map=start";
    sawSessionOptionProxy = sawSessionOptionProxy || line.Pos(L"session-option=ProxyMethod|") == 1;
    sawSessionOptionNoPort = sawSessionOptionNoPort || (line.Pos(L"session-option=ProxyMethod|") == 1 && line.Pos(L"|policy=do-not-port-directly|") > 0);
    sawSessionOptionState = sawSessionOptionState || line == L"session-option-map-state=ok";
  }
  assert(sawSessionOptionStart);
  assert(sawSessionOptionProxy);
  assert(sawSessionOptionNoPort);
  assert(sawSessionOptionState);

  TAppCoreResult sessionOptionMissing = app.Run({L"session-option-map", L"absolutely-not-a-session-option"});
  assert(sessionOptionMissing.ExitCode == 2);

  TAppCoreResult sessionDataMap = app.Run({L"session-data-map", L"host-key"});
  assert(sessionDataMap.ExitCode == 0);
  bool sawSessionDataMapStart = false;
  bool sawSessionDataMapHostKey = false;
  bool sawSessionDataMapOk = false;
  for (const UnicodeString &line : sessionDataMap.Lines) {
    sawSessionDataMapStart = sawSessionDataMapStart || line == L"session-data-map=start";
    sawSessionDataMapHostKey = sawSessionDataMapHostKey || line.Pos(L"session-data-map-row=HostKey|") == 1;
    sawSessionDataMapOk = sawSessionDataMapOk || line == L"session-data-map-state=ok";
  }
  assert(sawSessionDataMapStart);
  assert(sawSessionDataMapHostKey);
  assert(sawSessionDataMapOk);

  TAppCoreResult sessionDataMapMissing = app.Run({L"session-data-map", L"absolutely-not-a-session-data-key"});
  assert(sessionDataMapMissing.ExitCode == 2);

  TAppCoreResult sessionDefaults = app.Run({L"session-defaults-preview", L"sftp://demo@example.com:2222/home/demo"});
  assert(sessionDefaults.ExitCode == 0);
  bool sawSessionDefaultsStart = false;
  bool sawSessionDefaultsCustomPort = false;
  bool sawSessionDefaultsBackend = false;
  bool sawSessionDefaultsState = false;
  for (const UnicodeString &line : sessionDefaults.Lines) {
    sawSessionDefaultsStart = sawSessionDefaultsStart || line == L"session-defaults-preview=start";
    sawSessionDefaultsCustomPort = sawSessionDefaultsCustomPort || line == L"session-default-port-state=custom";
    sawSessionDefaultsBackend = sawSessionDefaultsBackend || line == L"session-default-backend=OpenSSH sftp/ssh";
    sawSessionDefaultsState = sawSessionDefaultsState || line == L"session-defaults-preview-state=ok";
  }
  assert(sawSessionDefaultsStart);
  assert(sawSessionDefaultsCustomPort);
  assert(sawSessionDefaultsBackend);
  assert(sawSessionDefaultsState);

  TAppCoreResult sessionDefaultsStrict = app.Run({L"session-defaults-preview", L"ftp", L"--strict"});
  assert(sessionDefaultsStrict.ExitCode == 4);
  bool sawSessionDefaultsRisk = false;
  for (const UnicodeString &line : sessionDefaultsStrict.Lines) {
    sawSessionDefaultsRisk = sawSessionDefaultsRisk || line == L"session-default-risk=cleartext-ftp";
  }
  assert(sawSessionDefaultsRisk);

  const std::filesystem::path previewImportPath = std::filesystem::temp_directory_path() / "linscp-appcore-preview-import-sites.ini";
  {
    std::ofstream out(previewImportPath);
    out << "[Sessions\\AppImported]\n";
    out << "Protocol=1\n";
    out << "HostName=scp.example.com\n";
    out << "UserName=ops\n";
    out << "RemoteDirectory=/opt/app\n";
    out << "ProxyMethod=2\n";
  }
  TAppCoreResult sessionImportPreview = app.Run({L"session-import-preview", UTF8ToString(ByteString(previewImportPath.generic_string()))});
  TAppCoreResult sessionImportPlan = app.Run({L"session-import-plan", UTF8ToString(ByteString(previewImportPath.generic_string()))});
  std::filesystem::remove(previewImportPath);
  assert(sessionImportPreview.ExitCode == 0);
  assert(sessionImportPlan.ExitCode == 0);
  bool sawSessionImportStart = false;
  bool sawSessionImportAppImported = false;
  bool sawSessionImportHost = false;
  bool sawSessionImportMapped = false;
  bool sawSessionImportState = false;
  for (const UnicodeString &line : sessionImportPreview.Lines) {
    sawSessionImportStart = sawSessionImportStart || line == L"session-import-preview=start";
    sawSessionImportAppImported = sawSessionImportAppImported || line.Pos(L"session-import-section=AppImported|state=importable|") == 1;
    sawSessionImportHost = sawSessionImportHost || line.Pos(L"session-import-field=AppImported|key=HostName|status=native|policy=map|") == 1;
    sawSessionImportMapped = sawSessionImportMapped || line.Pos(L"session-import-preview-mapped-field-count=") == 1;
    sawSessionImportState = sawSessionImportState || line == L"session-import-preview-state=ok" || line == L"session-import-preview-state=warn";
  }
  assert(sawSessionImportStart);
  assert(sawSessionImportAppImported);
  assert(sawSessionImportHost);
  assert(sawSessionImportMapped);
  assert(sawSessionImportState);

  bool sawSessionImportPlanStart = false;
  bool sawSessionImportPlanCommand = false;
  bool sawSessionImportPlanArgv = false;
  bool sawSessionImportPlanWarning = false;
  bool sawSessionImportPlanState = false;
  for (const UnicodeString &line : sessionImportPlan.Lines) {
    sawSessionImportPlanStart = sawSessionImportPlanStart || line == L"session-import-plan=start";
    sawSessionImportPlanCommand = sawSessionImportPlanCommand || line.Pos(L"session-import-plan-command=1|./linscp session-save AppImported scp://ops@scp.example.com/opt/app") == 1;
    sawSessionImportPlanArgv = sawSessionImportPlanArgv || line == L"session-import-plan-argv=1|session-save|AppImported|scp://ops@scp.example.com/opt/app";
    sawSessionImportPlanWarning = sawSessionImportPlanWarning || line.Pos(L"session-import-plan-warning=AppImported|field=ProxyMethod|") == 1;
    sawSessionImportPlanState = sawSessionImportPlanState || line == L"session-import-plan-state=warn";
  }
  assert(sawSessionImportPlanStart);
  assert(sawSessionImportPlanCommand);
  assert(sawSessionImportPlanArgv);
  assert(sawSessionImportPlanWarning);
  assert(sawSessionImportPlanState);

  const std::filesystem::path applyImportPath = std::filesystem::temp_directory_path() / "linscp-appcore-apply-import-sites.ini";
  {
    std::ofstream out(applyImportPath);
    out << "[Sessions\\ApplyImported]\n";
    out << "Protocol=0\n";
    out << "HostName=apply.example.com\n";
    out << "UserName=deploy\n";
    out << "RemoteDirectory=/srv/apply\n";
    out << "PublicKeyFile=/tmp/apply.key\n";
    out << "[Bookmarks\\ApplyImportedRoot]\n";
    out << "LocalDirectory=/tmp/apply-local\n";
    out << "RemoteDirectory=/srv/apply\n";
    out << "Node=ApplyImported\n";
  }
  TAppCoreResult sessionImportApplyDryRun = app.Run({L"session-import-apply", UTF8ToString(ByteString(applyImportPath.generic_string())), L"--dry-run"});
  TAppCoreResult sessionImportApply = app.Run({L"session-import-apply", UTF8ToString(ByteString(applyImportPath.generic_string())), L"--no-export"});
  TAppCoreResult sessionImportVerify = app.Run({L"session-import-verify", UTF8ToString(ByteString(applyImportPath.generic_string()))});
  std::filesystem::remove(applyImportPath);
  assert(sessionImportApplyDryRun.ExitCode == 0);
  assert(sessionImportApply.ExitCode == 0);
  assert(sessionImportVerify.ExitCode == 0);
  bool sawSessionImportApplyDryRun = false;
  for (const UnicodeString &line : sessionImportApplyDryRun.Lines) {
    sawSessionImportApplyDryRun = sawSessionImportApplyDryRun || line.Pos(L"session-import-apply-session=ApplyImported|state=dry-run|url=sftp://deploy@apply.example.com/srv/apply") == 1;
  }
  assert(sawSessionImportApplyDryRun);
  bool sawSessionImportApplySaved = false;
  bool sawSessionImportApplyBookmarkSaved = false;
  bool sawSessionImportApplyState = false;
  for (const UnicodeString &line : sessionImportApply.Lines) {
    sawSessionImportApplySaved = sawSessionImportApplySaved || line.Pos(L"session-import-apply-session=ApplyImported|state=saved|url=sftp://deploy@apply.example.com/srv/apply") == 1;
    sawSessionImportApplyBookmarkSaved = sawSessionImportApplyBookmarkSaved || line.Pos(L"session-import-apply-bookmark=ApplyImportedRoot|state=saved|local=/tmp/apply-local|remote=/srv/apply|node=ApplyImported") == 1;
    sawSessionImportApplyState = sawSessionImportApplyState || line == L"session-import-apply-state=ok" || line == L"session-import-apply-state=warn";
  }
  assert(sawSessionImportApplySaved);
  assert(sawSessionImportApplyBookmarkSaved);
  assert(sawSessionImportApplyState);
  bool sawSessionImportVerifySession = false;
  bool sawSessionImportVerifyBookmark = false;
  bool sawSessionImportVerifyState = false;
  for (const UnicodeString &line : sessionImportVerify.Lines) {
    sawSessionImportVerifySession = sawSessionImportVerifySession || line.Pos(L"session-import-verify-session=ApplyImported|state=matched|") == 1;
    sawSessionImportVerifyBookmark = sawSessionImportVerifyBookmark || line.Pos(L"session-import-verify-bookmark=ApplyImportedRoot|state=matched|") == 1;
    sawSessionImportVerifyState = sawSessionImportVerifyState || line == L"session-import-verify-state=ok" || line == L"session-import-verify-state=warn";
  }
  assert(sawSessionImportVerifySession);
  assert(sawSessionImportVerifyBookmark);
  assert(sawSessionImportVerifyState);
  TAppCoreResult applyImportedInfo = app.Run({L"session-info", L"ApplyImported"});
  assert(applyImportedInfo.ExitCode == 0);
  bool sawApplyImportedInfo = false;
  for (const UnicodeString &line : applyImportedInfo.Lines) {
    sawApplyImportedInfo = sawApplyImportedInfo || line == L"session-info=ApplyImported";
  }
  assert(sawApplyImportedInfo);

  TAppCoreResult keyCopyIdDryRun = app.Run({L"key-copy-id", L"sftp://demo@example.com/tmp", L"build/selftest_ed25519.pub", L"--dry-run"});
  assert(keyCopyIdDryRun.ExitCode == 0);
  bool sawKeyCopyIdState = false;
  bool sawKeyCopyIdCommand = false;
  for (const UnicodeString &line : keyCopyIdDryRun.Lines) {
    sawKeyCopyIdState = sawKeyCopyIdState || line == L"state=queued-model-key-copy-id";
    sawKeyCopyIdCommand = sawKeyCopyIdCommand || line.Pos(L"ssh-copy-id-command=ssh-copy-id") == 1;
  }
  assert(sawKeyCopyIdState);
  assert(sawKeyCopyIdCommand);

  TAppCoreResult sessionCopyIdDryRun = app.Run({L"session-copy-id", L"AppImported", L"build/selftest_ed25519.pub", L"--dry-run"});
  assert(sessionCopyIdDryRun.ExitCode == 0);
  bool sawSessionCopyId = false;
  for (const UnicodeString &line : sessionCopyIdDryRun.Lines) {
    sawSessionCopyId = sawSessionCopyId || line == L"session-copy-id=AppImported";
  }
  assert(sawSessionCopyId);


  TAppCoreResult scriptDoctor = app.Run({L"script-doctor", L"option batch abort", L"open sftp://demo@example.com/tmp", L"mput config.ini config.ini", L"keepuptodate . /tmp", L"close"});
  assert(scriptDoctor.ExitCode == 0);
  bool sawScriptDoctorStart = false;
  bool sawScriptDoctorKeepUpToDate = false;
  bool sawScriptDoctorSupported = false;
  bool sawScriptDoctorState = false;
  for (const UnicodeString &line : scriptDoctor.Lines) {
    sawScriptDoctorStart = sawScriptDoctorStart || line == L"script-doctor=start";
    sawScriptDoctorKeepUpToDate = sawScriptDoctorKeepUpToDate || line == L"script-doctor-command=4|keepuptodate|category=transfer|compat=preview-only";
    sawScriptDoctorSupported = sawScriptDoctorSupported || line == L"script-doctor-supported=5";
    sawScriptDoctorState = sawScriptDoctorState || line == L"script-doctor-state=ok";
  }
  assert(sawScriptDoctorStart);
  assert(sawScriptDoctorKeepUpToDate);
  assert(sawScriptDoctorSupported);
  assert(sawScriptDoctorState);

  TAppCoreResult scriptDoctorBad = app.Run({L"script-doctor", L"--strict", L"put file.txt /tmp/file.txt", L"winscp-only-command foo"});
  assert(scriptDoctorBad.ExitCode == 2);
  bool sawScriptDoctorBeforeOpen = false;
  bool sawScriptDoctorUnsupported = false;
  for (const UnicodeString &line : scriptDoctorBad.Lines) {
    sawScriptDoctorBeforeOpen = sawScriptDoctorBeforeOpen || line == L"script-doctor-warning=1|put before open session";
    sawScriptDoctorUnsupported = sawScriptDoctorUnsupported || line == L"script-doctor-unsupported=2|winscp-only-command";
  }
  assert(sawScriptDoctorBeforeOpen);
  assert(sawScriptDoctorUnsupported);



  TAppCoreResult scriptPlan = app.Run({L"script-plan", L"--dry-run", L"open sftp://demo@example.com/tmp", L"put config.ini config.ini", L"get README.remote.txt build/script-readme.txt", L"call uname -a", L"copyid build/selftest_ed25519.pub", L"close"});
  assert(scriptPlan.ExitCode == 0);
  bool sawScriptPlanStart = false;
  bool sawScriptPlanUpload = false;
  bool sawScriptPlanDownload = false;
  bool sawScriptPlanExec = false;
  bool sawScriptPlanCopyId = false;
  bool sawScriptPlanState = false;
  for (const UnicodeString &line : scriptPlan.Lines) {
    sawScriptPlanStart = sawScriptPlanStart || line == L"script-plan=start";
    sawScriptPlanUpload = sawScriptPlanUpload || (line.Pos(L"script-plan-argv=2|upload|") == 1 && line.Pos(L"|--dry-run") > 0);
    sawScriptPlanDownload = sawScriptPlanDownload || line.Pos(L"script-plan-argv=3|download|") == 1;
    sawScriptPlanExec = sawScriptPlanExec || line.Pos(L"script-plan-argv=4|remote-exec|") == 1;
    sawScriptPlanCopyId = sawScriptPlanCopyId || line.Pos(L"script-plan-argv=5|key-copy-id|") == 1;
    sawScriptPlanState = sawScriptPlanState || line == L"script-plan-state=ok";
  }
  assert(sawScriptPlanStart);
  assert(sawScriptPlanUpload);
  assert(sawScriptPlanDownload);
  assert(sawScriptPlanExec);
  assert(sawScriptPlanCopyId);
  assert(sawScriptPlanState);


  TAppCoreResult script = app.Run({L"script", L"--dry-run", L"option batch abort", L"open sftp://demo@example.com/tmp", L"lcd .", L"ls", L"put config.ini config.ini", L"get README.remote.txt build/script-readme.txt", L"chmod README.remote.txt 0644", L"ln -s README.remote.txt README.remote.link", L"copyid build/selftest_ed25519.pub", L"call uname -a", L"close"});
  assert(script.ExitCode == 0);
  bool sawScriptCompleted = false;
  bool sawScriptUpload = false;
  bool sawScriptChmod = false;
  bool sawScriptCall = false;
  bool sawScriptSymlink = false;
  bool sawScriptCopyId = false;
  for (const UnicodeString &line : script.Lines) {
    sawScriptCompleted = sawScriptCompleted || line == L"script-state=completed";
    sawScriptUpload = sawScriptUpload || (line.Pos(L"script-output=") == 1 && line.Pos(L"transfer-direction=upload") > 0);
    sawScriptChmod = sawScriptChmod || (line.Pos(L"script-output=") == 1 && line.Pos(L"remote-action=chmod") > 0);
    sawScriptCall = sawScriptCall || (line.Pos(L"script-output=") == 1 && line.Pos(L"remote-action=exec") > 0);
    sawScriptSymlink = sawScriptSymlink || (line.Pos(L"script-output=") == 1 && line.Pos(L"remote-action=symlink") > 0);
    sawScriptCopyId = sawScriptCopyId || (line.Pos(L"script-output=") == 1 && line.Pos(L"state=queued-model-key-copy-id") > 0);
  }
  assert(sawScriptCompleted);
  assert(sawScriptUpload);
  assert(sawScriptChmod);
  assert(sawScriptCall);
  assert(sawScriptSymlink);
  assert(sawScriptCopyId);

  TAppCoreResult scriptCompat = app.Run({L"script", L"--dry-run", L"option batch abort", L"option include *.cpp", L"option exclude *.tmp", L"option synchdelete on", L"option failonnomatch off", L"option", L"binary", L"open sftp://demo@example.com/tmp", L"mput config.ini config.ini", L"recv README.remote.txt build/script-recv.txt", L"rmdir old-folder", L"keepuptodate . /tmp", L"close"});
  assert(scriptCompat.ExitCode == 0);
  bool sawScriptInclude = false;
  bool sawScriptExclude = false;
  bool sawScriptSynchDelete = false;
  bool sawScriptMput = false;
  bool sawScriptRecv = false;
  bool sawScriptRmdir = false;
  bool sawScriptKeepUpToDate = false;
  for (const UnicodeString &line : scriptCompat.Lines) {
    sawScriptInclude = sawScriptInclude || line == L"script-output=2|script-option=include *.cpp" || line == L"script-include-final=*.cpp";
    sawScriptExclude = sawScriptExclude || line == L"script-output=3|script-option=exclude *.tmp" || line == L"script-exclude-final=*.tmp";
    sawScriptSynchDelete = sawScriptSynchDelete || line == L"script-synchdelete-final=on";
    sawScriptMput = sawScriptMput || (line.Pos(L"script-output=") == 1 && line.Pos(L"transfer-direction=upload") > 0);
    sawScriptRecv = sawScriptRecv || (line.Pos(L"script-output=") == 1 && line.Pos(L"transfer-direction=download") > 0);
    sawScriptRmdir = sawScriptRmdir || (line.Pos(L"script-output=11|") == 1 && (line.Pos(L"remote-action=delete") > 0 || line.Pos(L"operation=SFTP recursive rm") > 0 || line.Pos(L"operation=delete-dir:") > 0));
    sawScriptKeepUpToDate = sawScriptKeepUpToDate || (line.Pos(L"script-output=") == 1 && line.Pos(L"script-keepuptodate-mode=preview-only") > 0);
  }
  assert(sawScriptInclude);
  assert(sawScriptExclude);
  assert(sawScriptSynchDelete);
  assert(sawScriptMput);
  assert(sawScriptRecv);
  assert(sawScriptRmdir);
  assert(sawScriptKeepUpToDate);

  {
    std::ofstream scriptFile("build/appcore-script.txt", std::ios::binary);
    scriptFile << "option batch abort\n";
    scriptFile << "open sftp://demo@example.com/tmp\n";
    scriptFile << "ls\n";
    scriptFile << "close\n";
  }
  TAppCoreResult scriptFile = app.Run({L"script-file", L"build/appcore-script.txt", L"--dry-run"});
  assert(scriptFile.ExitCode == 0);
  bool sawScriptFile = false;
  for (const UnicodeString &line : scriptFile.Lines) {
    sawScriptFile = sawScriptFile || line == L"script-file=build/appcore-script.txt";
  }
  assert(sawScriptFile);

  std::ostringstream out;
  std::ostringstream err;
  char arg0[] = "linscp";
  char arg1[] = "--version";
  char *argv[] = {arg0, arg1};
  int rc = RunLinScpCli(2, argv, out, err);
  assert(rc == 0);
  assert(out.str().find("LinSCP core runner") != std::string::npos);
  assert(err.str().empty());

  assert(ConsoleVersionString() == L"10/266");
  std::filesystem::remove(db);
  std::filesystem::remove(cfg);
  unsetenv("LINSCP_DB_PATH");
  unsetenv("LINSCP_CONFIG_PATH");
  return 0;
}
