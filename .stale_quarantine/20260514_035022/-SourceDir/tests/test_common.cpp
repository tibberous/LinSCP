#include "linscp/Common.h"
#include <cassert>

using namespace linscp;

int main() {
  assert(ReplaceChar(L"a:b", L':', L'-') == L"a-b");
  assert(DeleteChar(L"a:b:c", L':') == L"abc");
  assert(MakeValidFileName(L"bad/name?.txt") == L"bad-name-.txt");
  assert(BooleanToEngStr(true) == L"Yes");
  assert(DefaultStr(L"", L"fallback") == L"fallback");
  assert(DelimitStr(L"a\"b") == L"\"a\"\"b\"");
  assert(RemoveEmptyLines(L"a\n\n b \n") == L"a\n b ");
  assert(IsNumber(L"12345"));
  UnicodeString b64 = EncodeStrToBase64(RawByteString("hello"));
  assert(DecodeBase64ToStr(b64) == RawByteString("hello"));
  assert(Base64ToUrlSafe(L"ab+c/=") == L"ab-c_");
  assert(StripPathQuotes(L"\"/tmp/a b\"") == L"/tmp/a b");
  UnicodeString program, params, dir;
  SplitCommand(L"\"/usr/bin/ssh\" user@example", program, params, dir);
  assert(program == L"/usr/bin/ssh");
  assert(params == L"user@example");
  assert(ExtractProgramName(L"/usr/bin/ssh -V") == L"ssh");
  assert(FormatCommand(L"/tmp/a b", L"--x") == L"\"/tmp/a b\" --x");
  assert(SamePaths(L"/tmp/../tmp/a", L"/tmp/a"));
  assert(CombinePaths(L"/tmp", L"a") == L"/tmp/a");
  assert(ContainsTextSemiCaseSensitive(L"LinSCP", L"scp"));
  assert(IsReservedName(L"CON"));
  unsigned char bytes[2] = {0xAB, 0xCD};
  assert(BytesToHex(bytes, 2, true, L':') == L"AB:CD");
  assert(DecodeUrlChars(L"a%20b+c") == L"a b c");
  assert(EncodeUrlPath(L"/a b").Pos(L"%20") > 0);
  assert(AppendUrlParams(L"https://x/y", L"a=b") == L"https://x/y?a=b");
  assert(ExtractFileNameFromUrl(L"https://x/y/z.txt?q=1") == L"z.txt");
  assert(IsDomainOrSubdomain(L"a.example.com", L"example.com"));
  assert(IsHttpUrl(L"http://example.com"));
  assert(IsHttpOrHttpsUrl(L"https://example.com"));
  assert(ChangeUrlProtocol(L"http://example.com", L"https") == L"https://example.com");
  TStrings strings;
  SetStringValueEvenIfEmpty(&strings, L"name", L"");
  assert(strings.GetValue(L"name") == L"");
  assert(!GetEnvironmentInfo().IsEmpty());
  return 0;
}
