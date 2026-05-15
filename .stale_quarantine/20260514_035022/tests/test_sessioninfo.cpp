#include "linscp/SessionInfo.h"
#include "linscp/Configuration.h"

#include <iostream>
#include <string>

using namespace linscp;

namespace {
void require(bool value, const char *message) {
  if (!value) {
    std::cerr << message << std::endl;
    std::exit(1);
  }
}

bool contains(const std::vector<UnicodeString> &lines, const UnicodeString &needle) {
  for (const auto &line : lines) {
    if (line.Pos(needle) > 0) {
      return true;
    }
  }
  return false;
}
}

int main() {
  require(XmlEscape(L"a&b<c>d") == L"a&amp;b&lt;c&gt;d", "XML escape failed");
  require(XmlAttributeEscape(L"line\n\"x\"").Pos(L"#10;") > 0, "attribute newline escape failed");

  TSessionInfo sessionInfo;
  require(!sessionInfo.CertificateVerifiedManually, "session cert flag default failed");

  TFileSystemInfo fsInfo;
  require(!fsInfo.IsCapable[fcRename], "filesystem capability default failed");
  fsInfo.IsCapable[fcRename] = true;
  require(fsInfo.IsCapable[fcRename], "filesystem capability set failed");

  TConfiguration configuration;
  TActionLog actionLog(0.0, &configuration);
  {
    TUploadSessionAction upload(&actionLog);
    upload.FileName(L"local.txt");
    upload.Destination(L"/remote/local.txt");
    upload.Size(12345);
  }
  {
    TChmodSessionAction chmod(&actionLog, L"/remote/local.txt", TRights(L"0644"));
    chmod.Recursive();
  }
  {
    TCallSessionAction call(&actionLog, L"ls -la", L"/remote");
    call.AddOutput(L"ok", false);
    call.ExitCode(0);
  }
  require(contains(actionLog.Lines(), L"<upload>"), "upload action not recorded");
  require(contains(actionLog.Lines(), L"value=\"12345\""), "upload size not recorded");
  require(contains(actionLog.Lines(), L"recursive=\"true\""), "recursive flag not recorded");
  require(contains(actionLog.Lines(), L"exitcode"), "call exit code not recorded");

  actionLog.BeginGroup(L"batch & deploy");
  actionLog.AddFailure(new Exception(L"failure <reason>"));
  actionLog.EndGroup();
  require(contains(actionLog.Lines(), L"batch &amp; deploy"), "group escaping failed");
  require(contains(actionLog.Lines(), L"failure &lt;reason&gt;"), "failure message escaping failed");

  TSessionLog child(nullptr, 0.0, nullptr, &configuration);
  TSessionLog parent(nullptr, 0.0, nullptr, &configuration);
  child.SetParent(&parent, L"child");
  child.Add(llOutput, L"hello");
  child.AddException(new Exception(L"bad & worse"));
  require(contains(child.Lines(), L"hello"), "session log child line failed");
  require(contains(parent.Lines(), L"hello"), "session log parent reflection failed");
  require(contains(child.Lines(), L"bad &amp; worse"), "session log exception escaping failed");

  TApplicationLog appLog;
  appLog.Enable(L"/tmp/linscp-app.log");
  appLog.AddStartupInfo();
  appLog.Log(L"manual entry");
  require(appLog.Logging(), "application log enable failed");
  require(contains(appLog.Lines(), L"manual entry"), "application log line failed");

  std::cout << "LinSCP SessionInfo port smoke test passed" << std::endl;
  return 0;
}
