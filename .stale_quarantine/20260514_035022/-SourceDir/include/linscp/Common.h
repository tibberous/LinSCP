#pragma once

#include "linscp/Compat.h"

namespace linscp {

extern const UnicodeString AnyMask;
extern const UnicodeString XmlDeclaration;
extern const wchar_t TokenPrefix;
extern const wchar_t NoReplacement;
extern const wchar_t TokenReplacement;
extern const UnicodeString LocalInvalidChars;
extern const UnicodeString PasswordMask;
extern const UnicodeString Ellipsis;
extern const UnicodeString TitleSeparator;
extern const UnicodeString HttpProtocol;
extern const UnicodeString HttpsProtocol;
extern const UnicodeString ProtocolSeparator;

UnicodeString ReplaceChar(UnicodeString str, wchar_t a, wchar_t b);
UnicodeString DeleteChar(UnicodeString str, wchar_t ch);
void Shred(UnicodeString &str);
void Shred(RawByteString &str);
UnicodeString AnsiToString(const RawByteString &value);
UnicodeString UTFToString(const RawByteString &value);
UnicodeString MakeValidFileName(UnicodeString fileName);
UnicodeString BooleanToEngStr(bool value);
UnicodeString DefaultStr(const UnicodeString &value, const UnicodeString &fallback);
UnicodeString CopyToChar(const UnicodeString &value, wchar_t delimiter, bool trim);
UnicodeString RemoveSuffix(const UnicodeString &value, const UnicodeString &suffix, bool removeNumbersAfterSuffix = false);
UnicodeString DelimitStr(const UnicodeString &value, wchar_t quote = L'"');
UnicodeString MidStr(const UnicodeString &text, int start);
UnicodeString ShellQuoteStr(const UnicodeString &value);
UnicodeString RemoveEmptyLines(const UnicodeString &value);
bool IsNumber(const UnicodeString &value);
UnicodeString EncodeStrToBase64(const RawByteString &value);
RawByteString DecodeBase64ToStr(const UnicodeString &value);
UnicodeString Base64ToUrlSafe(const UnicodeString &value);
bool SameChecksum(const UnicodeString &left, const UnicodeString &right, bool base64);
UnicodeString SystemTemporaryDirectory();
UnicodeString StripPathQuotes(UnicodeString path);
UnicodeString AddQuotes(UnicodeString value);
UnicodeString AddPathQuotes(UnicodeString path);
void SplitCommand(UnicodeString command, UnicodeString &program, UnicodeString &params, UnicodeString &dir);
UnicodeString ValidLocalFileName(UnicodeString fileName);
UnicodeString ExtractProgram(UnicodeString command);
UnicodeString ExtractProgramName(UnicodeString command);
UnicodeString FormatCommand(UnicodeString program, UnicodeString params);
UnicodeString EscapeParam(const UnicodeString &param);
UnicodeString StringsToParams(TStrings *strings);
UnicodeString ExpandEnvironmentVariables(const UnicodeString &value);
bool SamePaths(const UnicodeString &left, const UnicodeString &right);
UnicodeString CombinePaths(const UnicodeString &left, const UnicodeString &right);
UnicodeString GetNormalizedPath(const UnicodeString &path);
UnicodeString GetCanonicalPath(const UnicodeString &path);
bool ContainsTextSemiCaseSensitive(const UnicodeString &text, const UnicodeString &subText);
bool IsReservedName(UnicodeString fileName);
UnicodeString ByteToHex(unsigned char value, bool upperCase);
UnicodeString BytesToHex(const unsigned char *bytes, size_t length, bool upperCase = true, wchar_t separator = L'\0');
UnicodeString BytesToHex(RawByteString bytes, bool upperCase = true, wchar_t separator = L'\0');
RawByteString HexToBytesStrict(const UnicodeString &hex);
bool IsLowerCaseLetter(wchar_t ch);
bool IsUpperCaseLetter(wchar_t ch);
bool IsDigit(wchar_t ch);
bool IsHex(wchar_t ch);
UnicodeString DecodeUrlChars(UnicodeString value);
UnicodeString EncodeUrlString(UnicodeString value);
UnicodeString EncodeUrlPath(UnicodeString value);
UnicodeString AppendUrlParams(UnicodeString url, UnicodeString params);
UnicodeString ExtractFileNameFromUrl(const UnicodeString &url);
bool IsDomainOrSubdomain(const UnicodeString &fullDomain, const UnicodeString &domain);
bool IsHttpUrl(const UnicodeString &value);
bool IsHttpOrHttpsUrl(const UnicodeString &value);
UnicodeString ChangeUrlProtocol(const UnicodeString &value, const UnicodeString &protocol);
UnicodeString StripEllipsis(const UnicodeString &value);
UnicodeString GetOSInfo();
UnicodeString GetEnvironmentInfo();
void SetStringValueEvenIfEmpty(TStrings *strings, const UnicodeString &name, const UnicodeString &value);
UnicodeString GetDividerLine();

} // namespace linscp
