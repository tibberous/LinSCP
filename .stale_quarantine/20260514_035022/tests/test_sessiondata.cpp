#include "linscp/SessionData.h"

#include <cassert>
#include <iostream>

using namespace linscp;

int main() {
  assert(IsSshProtocol(fsSFTP));
  assert(!IsSshProtocol(fsFTP));
  assert(DefaultPortForProtocol(fsSFTP) == 22);
  assert(DefaultPortForProtocol(fsWebDAV, ftpsExplicitTls, true) == 443);
  assert(ProtocolFromUrlName(L"sftp") == fsSFTP);

  TSessionData session;
  assert(session.ParseUrl(L"sftp://trenton:coffee@example.com:2222/home/trenton"));
  assert(session.FSProtocol == fsSFTP);
  assert(session.HostName == L"example.com");
  assert(session.PortNumber == 2222);
  assert(session.UserName == L"trenton");
  assert(session.Password == L"coffee");
  assert(session.RemoteDirectory == L"/home/trenton");
  assert(session.SessionUrl(sufUserName | sufPassword).Pos(L"sftp://trenton:coffee@example.com:2222") == 1);

  TSessionData same;
  same.ParseUrl(L"sftp://trenton@example.com:2222/");
  assert(session.IsSameSite(same));

  session.SetProtocol(fsFTP);
  assert(session.PortNumber == 21);

  TSessionData s3;
  assert(s3.ParseUrl(L"s3://AKIA:secret@example-bucket;region=us-west-2;endpoint=s3.us-west-2.amazonaws.com/projects"));
  assert(s3.FSProtocol == fsS3);
  assert(s3.HostName == L"example-bucket");
  assert(s3.UserName == L"AKIA");
  assert(s3.Password == L"secret");
  assert(s3.S3Region == L"us-west-2");
  assert(s3.S3Endpoint == L"s3.us-west-2.amazonaws.com");
  assert(s3.RemoteDirectory == L"/projects");

  std::cout << "LinSCP SessionData port smoke test passed\n";
  return 0;
}
