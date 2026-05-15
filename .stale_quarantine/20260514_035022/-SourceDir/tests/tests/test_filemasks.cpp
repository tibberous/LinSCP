#include "linscp/FileMasks.h"

#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool value, const char *message) {
  if (!value) throw std::runtime_error(message);
}

int main() {
  TFileMasks masks(L"*.txt;docs/*|secret*;*.bak;tmp/");
  TFileMasks::TParams params;

  require(masks.MatchesFileName(L"readme.txt", false, &params), "include txt");
  require(masks.MatchesFileName(L"docs/manual.md", false, &params), "include path mask");
  require(!masks.MatchesFileName(L"secret.txt", false, &params), "exclude secret wins");
  require(!masks.MatchesFileName(L"notes.bak", false, &params), "exclude extension wins");
  require(!masks.MatchesFileName(L"tmp", true, &params), "directory exclude wins");
  require(masks.IncludeFileMasksStr()->Count() == 2, "include file masks split");
  require(masks.ExcludeDirectoryMasksStr()->Count() == 1, "directory masks split");

  TFileMasks dirMasks(1);
  dirMasks.SetMask(L"src;build|cache");
  require(dirMasks.MatchesFileName(L"src", true, nullptr), "forced dir include");
  require(!dirMasks.MatchesFileName(L"cache", true, nullptr), "forced dir exclude");

  UnicodeString escaped = TFileMasks::EscapeMask(L"a*b?.txt");
  require(escaped.Pos(L"\\*") > 0 && escaped.Pos(L"\\?") > 0, "escape wildcards");
  require(MaskFileName(L"report.txt", L"copy-*") == L"copy-report.txt", "mask filename star");
  require(IsEffectiveFileNameMask(L"*.cpp"), "effective mask");
  require(DelimitFileNameMask(L"my mask.txt") == L"\"my mask.txt\"", "delimit mask");

  std::cout << "LinSCP FileMasks port smoke test passed\n";
  return 0;
}
