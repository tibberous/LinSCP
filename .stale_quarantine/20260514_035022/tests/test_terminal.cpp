#include "linscp/Terminal.h"
#include <cassert>

using namespace linscp;

int main() {
  TSessionData data;
  data.SetProtocol(fsSFTP);
  TTerminal terminal;
  terminal.SetSessionData(&data);
  terminal.Open();
  assert(terminal.Active());
  assert(terminal.FSProtocol() == cfsSFTP);
  terminal.ChangeDirectory(L"/var/www");
  assert(terminal.CurrentDirectory() == L"/var/www");
  terminal.RememberPassword(RawByteString("pw"));
  assert(terminal.RememberedPassword() == RawByteString("pw"));
  terminal.Close();
  assert(!terminal.Active());
  assert(CurrentFSProtocolName(cfsWebDAV) == L"WebDAV");
  return 0;
}
