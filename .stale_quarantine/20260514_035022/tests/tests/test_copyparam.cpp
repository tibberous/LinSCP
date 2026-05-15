#include "linscp/CopyParam.h"

#include <iostream>
#include <stdexcept>

using namespace linscp;

static void require(bool value, const char *message) {
  if (!value) throw std::runtime_error(message);
}

int main() {
  TCopyParamType copy;
  TFileMasks::TParams params;
  copy.SetTransferMode(tmAutomatic);
  require(copy.UseAsciiTransfer(L"index.html", osLocal, params), "automatic ascii html");
  require(!copy.UseAsciiTransfer(L"image.png", osLocal, params), "automatic binary png");

  copy.SetFileNameCase(ncUpperCase);
  require(copy.ChangeFileName(L"alpha.txt", osRemote, true) == L"ALPHA.TXT", "uppercase filename");
  copy.SetFileNameCase(ncFirstUpperCase);
  require(copy.ChangeFileName(L"aLPHA.txt", osRemote, true) == L"Alpha.txt", "first upper filename");

  copy.SetResumeSupport(rsSmart);
  copy.SetResumeThreshold(1000);
  require(!copy.AllowResume(999, L"file.bin"), "smart resume below threshold");
  require(copy.AllowResume(1000, L"file.bin"), "smart resume threshold");
  copy.SetResumeSupport(rsOff);
  require(!copy.AllowResume(5000, L"file.bin"), "resume off");

  copy.SetLocalInvalidChars(L":?*");
  require(copy.ValidLocalFileName(L"bad:name?.txt") == L"bad-name-.txt", "valid local filename");
  require(copy.ValidLocalPath(L"dir/bad:name.txt") == L"dir/bad-name.txt", "valid local path");

  copy.SetIncludeFileMask(TFileMasks(L"*.cpp|test*"));
  require(copy.AllowTransfer(L"main.cpp", osLocal, false, params, false), "allow included file");
  require(!copy.AllowTransfer(L"test.cpp", osLocal, false, params, false), "exclude test file");
  copy.TransferSkipList()->Add(L"*.tmp");
  require(copy.SkipTransfer(L"scratch.tmp", false), "skip list mask");

  require(GetSpeedLimit(L"64K") == 64UL * 1024UL, "speed parse K");
  require(GetSpeedLimit(L"999999M") == MaxSpeed, "speed clamp max");
  require(SetSpeedLimit(1024UL * 1024UL) == L"1M", "speed format M");
  require(ReverseOperationSide(osLocal) == osRemote, "reverse local");
  require(ReverseOperationSide(osRemote) == osLocal, "reverse remote");

  THierarchicalStorage storage(L"nul");
  copy.SetTransferMode(tmAscii);
  copy.SetPreserveTime(false);
  copy.SetCPSLimit(256UL * 1024UL);
  copy.Save(&storage);
  TCopyParamType loaded;
  loaded.Load(&storage);
  require(loaded.TransferMode() == tmAscii, "load transfer mode");
  require(!loaded.PreserveTime(), "load preserve time");
  require(loaded.CPSLimit() == 256UL * 1024UL, "load cps");

  UnicodeString command = loaded.GenerateTransferCommandArgs(0, L"");
  require(command.Pos(L"-transfer=ascii") > 0, "generate command transfer");
  require(loaded.GetInfoStr(L";", 0).Pos(L"mode=ascii") > 0, "info string");

  std::cout << "LinSCP CopyParam port smoke test passed\n";
  return 0;
}
