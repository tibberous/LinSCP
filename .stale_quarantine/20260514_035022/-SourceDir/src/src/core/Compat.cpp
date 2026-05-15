// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Compat.h"

namespace linscp {

const UnicodeString EmptyStr(L"");


int RandomInt(int limit) {
  if (limit <= 0) {
    return 0;
  }
  if (RandomSeedValue() == 0) {
    Randomize();
  }
  unsigned int seed = static_cast<unsigned int>(RandomSeedValue());
  seed = seed * 1103515245U + 12345U;
  RandomSeedValue() = static_cast<int>(seed & 0x7fffffffU);
  return static_cast<int>((seed >> 16U) % static_cast<unsigned int>(limit));
}


int CompareLogicalText(const UnicodeString &left, const UnicodeString &right, bool caseInsensitive) {
  std::wstring a = caseInsensitive ? left.LowerCase().str() : left.str();
  std::wstring b = caseInsensitive ? right.LowerCase().str() : right.str();
  size_t ia = 0;
  size_t ib = 0;
  while (ia < a.size() && ib < b.size()) {
    if (std::iswdigit(a[ia]) && std::iswdigit(b[ib])) {
      size_t enda = ia;
      size_t endb = ib;
      while (enda < a.size() && std::iswdigit(a[enda])) {
        ++enda;
      }
      while (endb < b.size() && std::iswdigit(b[endb])) {
        ++endb;
      }
      std::wstring numa = a.substr(ia, enda - ia);
      std::wstring numb = b.substr(ib, endb - ib);
      numa.erase(0, numa.find_first_not_of(L'0'));
      numb.erase(0, numb.find_first_not_of(L'0'));
      if (numa.empty()) {
        numa = L"0";
      }
      if (numb.empty()) {
        numb = L"0";
      }
      if (numa.size() != numb.size()) {
        return numa.size() < numb.size() ? -1 : 1;
      }
      if (numa != numb) {
        return numa < numb ? -1 : 1;
      }
      ia = enda;
      ib = endb;
      continue;
    }
    if (a[ia] != b[ib]) {
      return a[ia] < b[ib] ? -1 : 1;
    }
    ++ia;
    ++ib;
  }
  if (ia == a.size() && ib == b.size()) {
    return 0;
  }
  return ia == a.size() ? -1 : 1;
}

bool TryStrToInt(const UnicodeString &text, int &value) {
  try {
    size_t parsed = 0;
    int result = std::stoi(text.str(), &parsed, 10);
    if (parsed != text.str().size()) {
      return false;
    }
    value = result;
    return true;
  } catch (...) {
    return false;
  }
}

int StrToInt(const UnicodeString &text) {
  size_t parsed = 0;
  int result = std::stoi(text.str(), &parsed, 10);
  if (parsed != text.str().size()) {
    throw std::invalid_argument("StrToInt found trailing characters");
  }
  return result;
}

int StrToIntDef(const UnicodeString &text, int fallback) {
  int value = fallback;
  return TryStrToInt(text, value) ? value : fallback;
}

UnicodeString IntToStr(int value) {
  return UnicodeString(std::to_wstring(value));
}

bool CutToken(UnicodeString &line, UnicodeString &token) {
  const std::wstring &src = line.str();
  size_t index = 0;
  while (index < src.size() && (src[index] == L' ' || src[index] == L'\t')) {
    ++index;
  }

  if (index >= src.size()) {
    line = L"";
    token = L"";
    return false;
  }

  std::wstring out;
  bool quoting = false;
  while (index < src.size()) {
    const wchar_t ch = src[index];
    if (!quoting && (ch == L' ' || ch == L'\t')) {
      break;
    }
    if (ch == L'"' && (index + 1 < src.size()) && src[index + 1] == L'"') {
      out.push_back(L'"');
      index += 2;
      continue;
    }
    if (ch == L'"') {
      quoting = !quoting;
      ++index;
      continue;
    }
    out.push_back(ch);
    ++index;
  }

  while (index < src.size() && (src[index] == L' ' || src[index] == L'\t')) {
    ++index;
  }
  token = UnicodeString(out);
  line = UnicodeString(src.substr(index));
  return true;
}


UnicodeString IntToHex(int value, int digits) {
  static const wchar_t *hex = L"0123456789ABCDEF";
  unsigned int current = static_cast<unsigned int>(value);
  std::wstring out;
  do {
    out.push_back(hex[current & 0x0F]);
    current >>= 4;
  } while (current != 0);
  while (static_cast<int>(out.size()) < digits) {
    out.push_back(L'0');
  }
  std::reverse(out.begin(), out.end());
  return UnicodeString(std::move(out));
}

UnicodeString ByteToHex(unsigned char value) { return IntToHex(value, 2); }
UnicodeString CharToHex(wchar_t value) { return IntToHex(static_cast<int>(value), 4); }


UnicodeString CutToChar(UnicodeString &text, wchar_t delimiter, bool trim) {
  const std::wstring src = text.str();
  const size_t pos = src.find(delimiter);
  UnicodeString result;
  if (pos == std::wstring::npos) {
    result = text;
    text = UnicodeString();
  } else {
    result = UnicodeString(src.substr(0, pos));
    text = UnicodeString(src.substr(pos + 1));
  }
  if (trim) {
    result = result.TrimRight();
    text = text.TrimLeft();
  }
  return result;
}

void PackStr(UnicodeString &text) {
  while (!text.IsEmpty() && text[text.Length()] == L'\0') {
    text.SetLength(text.Length() - 1);
  }
}

UnicodeString StandardTimestamp() {
  const auto now = std::chrono::system_clock::now();
  const std::time_t time = std::chrono::system_clock::to_time_t(now);
  std::tm tm{};
#if defined(_WIN32)
  localtime_s(&tm, &time);
#else
  localtime_r(&time, &tm);
#endif
  char buffer[32] = {};
  std::strftime(buffer, sizeof(buffer), "%Y-%m-%d %H:%M:%S", &tm);
  return UTF8ToString(ByteString(buffer));
}

void AddToList(UnicodeString &list, const UnicodeString &value, const UnicodeString &delimiter) {
  if (value.IsEmpty()) {
    return;
  }
  if (!list.IsEmpty()) {
    list += delimiter;
  }
  list += value;
}

} // namespace linscp
