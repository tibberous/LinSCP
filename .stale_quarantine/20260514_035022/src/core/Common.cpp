// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Common.h"

#include <cstdlib>
#include <filesystem>
#include <iomanip>
#include <sstream>

namespace linscp {

const UnicodeString AnyMask(L"*.*");
const UnicodeString XmlDeclaration(L"<?xml version=\"1.0\" encoding=\"UTF-8\"?>");
const wchar_t TokenPrefix = L'%';
const wchar_t NoReplacement = wchar_t(false);
const wchar_t TokenReplacement = wchar_t(true);
const UnicodeString LocalInvalidChars(L"/\\:*?\"<>|");
const UnicodeString PasswordMask(L"***");
const UnicodeString Ellipsis(L"...");
const UnicodeString TitleSeparator(L" \u2013 ");
const UnicodeString HttpProtocol(L"http");
const UnicodeString HttpsProtocol(L"https");
const UnicodeString ProtocolSeparator(L"://");

namespace {
std::string Narrow(const UnicodeString &value) {
  std::string out;
  for (wchar_t ch : value.str()) out.push_back(ch <= 0x7F ? static_cast<char>(ch) : '?');
  return out;
}
UnicodeString FromNarrow(const std::string &value) { return UnicodeString(value.c_str()); }
bool IsSafeUrlChar(wchar_t ch, bool path) {
  if ((ch >= L'a' && ch <= L'z') || (ch >= L'A' && ch <= L'Z') || (ch >= L'0' && ch <= L'9')) return true;
  if (ch == L'-' || ch == L'_' || ch == L'.' || ch == L'~') return true;
  return path && ch == L'/';
}
} // namespace

UnicodeString ReplaceChar(UnicodeString str, wchar_t a, wchar_t b) { for (int i=1;i<=str.Length();++i) if (str[i]==a) str[i]=b; return str; }
UnicodeString DeleteChar(UnicodeString str, wchar_t ch) { for (int p=str.Pos(ch); p>0; p=str.Pos(ch)) str.Delete(p,1); return str; }
void Shred(UnicodeString &str) { for (int i=1;i<=str.Length();++i) str[i]=L'\0'; str=L""; }
void Shred(RawByteString &str) { for (char &ch : str.mutable_str()) ch='\0'; str=""; }
UnicodeString AnsiToString(const RawByteString &value) { return UnicodeString(value.c_str()); }
UnicodeString UTFToString(const RawByteString &value) { return UTF8ToString(value); }
UnicodeString MakeValidFileName(UnicodeString fileName) { const UnicodeString illegal(L":;,=+<>|\"[] \\/?*"); for (wchar_t ch : illegal.str()) fileName = ReplaceChar(fileName, ch, L'-'); return fileName; }
UnicodeString BooleanToEngStr(bool value) { return value ? L"Yes" : L"No"; }
UnicodeString DefaultStr(const UnicodeString &value, const UnicodeString &fallback) { return value.IsEmpty() ? fallback : value; }
UnicodeString CopyToChar(const UnicodeString &value, wchar_t delimiter, bool trim) { UnicodeString temp=value; return CutToChar(temp, delimiter, trim); }
UnicodeString RemoveSuffix(const UnicodeString &value, const UnicodeString &suffix, bool removeNumbersAfterSuffix) {
  std::wstring text=value.str(); std::wstring suf=suffix.str();
  if (removeNumbersAfterSuffix) while (!text.empty() && std::iswdigit(text.back())) text.pop_back();
  if (text.size()>=suf.size() && text.substr(text.size()-suf.size())==suf) text.erase(text.size()-suf.size());
  return UnicodeString(text);
}
UnicodeString DelimitStr(const UnicodeString &value, wchar_t quote) { UnicodeString out(quote); for (wchar_t ch : value.str()) { if (ch==quote) out += quote; out += ch; } out += quote; return out; }
UnicodeString MidStr(const UnicodeString &text, int start) { return text.SubString(start, text.Length()); }
UnicodeString ShellQuoteStr(const UnicodeString &value) { return DelimitStr(value, L'\''); }
UnicodeString RemoveEmptyLines(const UnicodeString &value) {
  std::wstringstream in(value.str()); std::wstring line; UnicodeString out;
  while (std::getline(in,line)) { UnicodeString current(line); if (!current.Trim().IsEmpty()) { if (!out.IsEmpty()) out += L"\n"; out += current; } }
  return out;
}
bool IsNumber(const UnicodeString &value) { if (value.IsEmpty()) return false; for (wchar_t ch: value.str()) if (!std::iswdigit(ch)) return false; return true; }

UnicodeString EncodeStrToBase64(const RawByteString &value) {
  static const char table[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  const std::string &s=value.str(); std::string out;
  for (size_t i=0;i<s.size();i+=3) { unsigned int n=(static_cast<unsigned char>(s[i])<<16); if(i+1<s.size()) n|=(static_cast<unsigned char>(s[i+1])<<8); if(i+2<s.size()) n|=static_cast<unsigned char>(s[i+2]); out.push_back(table[(n>>18)&63]); out.push_back(table[(n>>12)&63]); out.push_back(i+1<s.size()?table[(n>>6)&63]:'='); out.push_back(i+2<s.size()?table[n&63]:'='); }
  return FromNarrow(out);
}
RawByteString DecodeBase64ToStr(const UnicodeString &value) {
  auto val=[](wchar_t ch)->int{ if(ch>=L'A'&&ch<=L'Z')return ch-L'A'; if(ch>=L'a'&&ch<=L'z')return ch-L'a'+26; if(ch>=L'0'&&ch<=L'9')return ch-L'0'+52; if(ch==L'+')return 62; if(ch==L'/')return 63; return -1; };
  std::string out; int bits=0, acc=0;
  for (wchar_t ch: value.str()) { if (ch==L'=') break; int v=val(ch); if(v<0) continue; acc=(acc<<6)|v; bits+=6; if(bits>=8){ bits-=8; out.push_back(static_cast<char>((acc>>bits)&0xFF)); }}
  return RawByteString(out);
}
UnicodeString Base64ToUrlSafe(const UnicodeString &value) { return DeleteChar(ReplaceChar(ReplaceChar(value,L'+',L'-'),L'/',L'_'),L'='); }
bool SameChecksum(const UnicodeString &left, const UnicodeString &right, bool base64) { return base64 ? Base64ToUrlSafe(left)==Base64ToUrlSafe(right) : SameText(left, right); }
UnicodeString SystemTemporaryDirectory() { return FromNarrow(std::filesystem::temp_directory_path().generic_string()); }
UnicodeString StripPathQuotes(UnicodeString path) { if (path.Length()>=2 && path[1]==L'"' && path[path.Length()]==L'"') return path.SubString(2,path.Length()-2); return path; }
UnicodeString AddQuotes(UnicodeString value) { return DelimitStr(value, L'"'); }
UnicodeString AddPathQuotes(UnicodeString path) { return path.Pos(L' ')>0 ? AddQuotes(path) : path; }
void SplitCommand(UnicodeString command, UnicodeString &program, UnicodeString &params, UnicodeString &dir) { command=command.Trim(); CutToken(command, program); params=command.Trim(); dir=L""; }
UnicodeString ValidLocalFileName(UnicodeString fileName) { for (wchar_t ch : LocalInvalidChars.str()) fileName=ReplaceChar(fileName,ch,L'-'); return fileName; }
UnicodeString ExtractProgram(UnicodeString command) { UnicodeString program, params, dir; SplitCommand(command,program,params,dir); return StripPathQuotes(program); }
UnicodeString ExtractProgramName(UnicodeString command) { std::filesystem::path p(Narrow(ExtractProgram(command))); return FromNarrow(p.filename().string()); }
UnicodeString FormatCommand(UnicodeString program, UnicodeString params) { return AddPathQuotes(program) + (params.IsEmpty()?L"":UnicodeString(L" ")+params); }
UnicodeString EscapeParam(const UnicodeString &param) { return AddQuotes(param); }
UnicodeString StringsToParams(TStrings *strings) { UnicodeString out; if(strings) for(const auto &s: strings->ValuesVector()) { if(!out.IsEmpty()) out+=L" "; out+=EscapeParam(s); } return out; }
UnicodeString ExpandEnvironmentVariables(const UnicodeString &value) {
  std::wstring src=value.str(); UnicodeString out;
  for(size_t i=0;i<src.size();) { if(src[i]==L'$' && i+1<src.size() && src[i+1]==L'{') { size_t e=src.find(L'}',i+2); if(e!=std::wstring::npos){ std::string key; for(size_t j=i+2;j<e;++j) key.push_back(static_cast<char>(src[j])); const char *v=std::getenv(key.c_str()); if(v) out+=UnicodeString(v); i=e+1; continue; }} out+=src[i++]; }
  return out;
}
bool SamePaths(const UnicodeString &left, const UnicodeString &right) { return GetNormalizedPath(left)==GetNormalizedPath(right); }
UnicodeString CombinePaths(const UnicodeString &left, const UnicodeString &right) { if(left.IsEmpty()) return right; if(right.IsEmpty()) return left; wchar_t sep=L'/'; return EndsStr(sep,left)?left+right:left+UnicodeString(sep)+right; }
UnicodeString GetNormalizedPath(const UnicodeString &path) { std::filesystem::path p(Narrow(path)); return FromNarrow(p.lexically_normal().generic_string()); }
UnicodeString GetCanonicalPath(const UnicodeString &path) { return GetNormalizedPath(path); }
bool ContainsTextSemiCaseSensitive(const UnicodeString &text, const UnicodeString &subText) { return text.Pos(subText)>0 || text.LowerCase().Pos(subText.LowerCase())>0; }
bool IsReservedName(UnicodeString fileName) { UnicodeString u=fileName.UpperCase(); return u==L"CON"||u==L"PRN"||u==L"AUX"||u==L"NUL"; }
UnicodeString ByteToHex(unsigned char value, bool upperCase) { UnicodeString h=linscp::ByteToHex(value); return upperCase?h:h.LowerCase(); }
UnicodeString BytesToHex(const unsigned char *bytes, size_t length, bool upperCase, wchar_t separator) { UnicodeString out; for(size_t i=0;i<length;++i){ if(i&&separator!=L'\0') out+=separator; out+=ByteToHex(bytes[i],upperCase);} return out; }
UnicodeString BytesToHex(RawByteString bytes, bool upperCase, wchar_t separator) { return BytesToHex(reinterpret_cast<const unsigned char*>(bytes.c_str()), static_cast<size_t>(bytes.Length()), upperCase, separator); }
RawByteString HexToBytesStrict(const UnicodeString &hex) { return HexToBytes(hex); }
bool IsLowerCaseLetter(wchar_t ch) { return ch>=L'a'&&ch<=L'z'; }
bool IsUpperCaseLetter(wchar_t ch) { return ch>=L'A'&&ch<=L'Z'; }
bool IsDigit(wchar_t ch) { return ch>=L'0'&&ch<=L'9'; }
bool IsHex(wchar_t ch) { return IsDigit(ch)||(ch>=L'a'&&ch<=L'f')||(ch>=L'A'&&ch<=L'F'); }
UnicodeString DecodeUrlChars(UnicodeString value) { UnicodeString out; for(int i=1;i<=value.Length();++i){ if(value[i]==L'%' && i+2<=value.Length() && IsHex(value[i+1])&&IsHex(value[i+2])){ out+=static_cast<wchar_t>(HexValue(static_cast<char>(value[i+1]))*16+HexValue(static_cast<char>(value[i+2]))); i+=2; } else if(value[i]==L'+') out+=L' '; else out+=value[i]; } return out; }
UnicodeString EncodeUrlString(UnicodeString value) { return EncodeUrlPath(value); }
UnicodeString EncodeUrlPath(UnicodeString value) { std::ostringstream out; for(wchar_t ch:value.str()){ if(IsSafeUrlChar(ch,true)) out<<static_cast<char>(ch); else out<<'%'<<std::uppercase<<std::hex<<std::setw(2)<<std::setfill('0')<<(static_cast<int>(ch)&0xFF)<<std::dec; } return FromNarrow(out.str()); }
UnicodeString AppendUrlParams(UnicodeString url, UnicodeString params) { if(params.IsEmpty()) return url; return url + (url.Pos(L'?')>0?L"&":L"?") + params; }
UnicodeString ExtractFileNameFromUrl(const UnicodeString &url) { std::wstring s=url.str(); size_t q=s.find(L'?'); if(q!=std::wstring::npos) s=s.substr(0,q); size_t p=s.find_last_of(L'/'); return UnicodeString(p==std::wstring::npos?s:s.substr(p+1)); }
bool IsDomainOrSubdomain(const UnicodeString &fullDomain, const UnicodeString &domain) { UnicodeString f=fullDomain.LowerCase(), d=domain.LowerCase(); return f==d || (f.Length()>d.Length() && f.SubString(f.Length()-d.Length()+1, d.Length())==d && f[f.Length()-d.Length()]==L'.'); }
bool IsHttpUrl(const UnicodeString &value) { return value.LowerCase().Pos(L"http://")==1; }
bool IsHttpOrHttpsUrl(const UnicodeString &value) { UnicodeString l=value.LowerCase(); return l.Pos(L"http://")==1 || l.Pos(L"https://")==1; }
UnicodeString ChangeUrlProtocol(const UnicodeString &value, const UnicodeString &protocol) { int p=value.Pos(ProtocolSeparator); return p>0 ? protocol+ProtocolSeparator+value.SubString(p+3,value.Length()) : protocol+ProtocolSeparator+value; }
UnicodeString StripEllipsis(const UnicodeString &value) { return RemoveSuffix(value, Ellipsis); }
UnicodeString GetOSInfo() { return L"Linux"; }
UnicodeString GetEnvironmentInfo() { return GetOSInfo()+L"; LinSCP GCC port"; }
void SetStringValueEvenIfEmpty(TStrings *strings, const UnicodeString &name, const UnicodeString &value) { if(strings) strings->SetValue(name,value); }
UnicodeString GetDividerLine() { return L"----------------------------------------"; }

} // namespace linscp
