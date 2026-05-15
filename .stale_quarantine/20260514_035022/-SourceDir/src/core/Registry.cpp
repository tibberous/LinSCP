// LinSCP - Linux-native WinSCP-style file transfer client
#include "linscp/Registry.h"

#include "linscp/DebugLog.h"

#include <fstream>
#include <sstream>

#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#endif

namespace linscp {
namespace {

std::string ReadAllBytes(const std::filesystem::path &path) {
  std::ifstream in(path, std::ios::binary);
  if (!in) return std::string();
  std::ostringstream ss;
  ss << in.rdbuf();
  return ss.str();
}

UnicodeString DecodeRegFileText(const std::string &bytes) {
  if (bytes.size() >= 2 && static_cast<unsigned char>(bytes[0]) == 0xFF && static_cast<unsigned char>(bytes[1]) == 0xFE) {
    std::wstring out;
    for (size_t i = 2; i + 1 < bytes.size(); i += 2) {
      const unsigned char lo = static_cast<unsigned char>(bytes[i]);
      const unsigned char hi = static_cast<unsigned char>(bytes[i + 1]);
      out.push_back(static_cast<wchar_t>(lo | (hi << 8)));
    }
    return UnicodeString(out);
  }
  if (bytes.size() >= 3 && static_cast<unsigned char>(bytes[0]) == 0xEF && static_cast<unsigned char>(bytes[1]) == 0xBB && static_cast<unsigned char>(bytes[2]) == 0xBF) {
    return UTF8ToString(ByteString(bytes.substr(3)));
  }
  return UTF8ToString(ByteString(bytes));
}

UnicodeString TrimLine(UnicodeString line) {
  if (!line.IsEmpty() && line[line.Length()] == L'\r') line.Delete(line.Length(), 1);
  return line.Trim();
}

UnicodeString NormalizeRegSectionPath(UnicodeString path) {
  path = path.Trim();
  // Wine user.reg uses Software\\Vendor\\Key, while Windows .reg exports often
  // use HKEY_CURRENT_USER\\Software\\Vendor\\Key.  Store both in a stable
  // single-backslash form so SubKeys can match either spelling.
  std::wstring raw = path.str();
  std::wstring out;
  bool previousBackslash = false;
  for (wchar_t ch : raw) {
    if (ch == L'\\') {
      if (!previousBackslash) out.push_back(ch);
      previousBackslash = true;
    } else {
      out.push_back(ch);
      previousBackslash = false;
    }
  }
  return UnicodeString(out);
}

UnicodeString RegUnescape(UnicodeString text) {
  std::wstring out;
  bool escape = false;
  for (wchar_t ch : text.str()) {
    if (escape) {
      if (ch == L'n') out.push_back(L'\n');
      else if (ch == L'r') out.push_back(L'\r');
      else if (ch == L't') out.push_back(L'\t');
      else out.push_back(ch);
      escape = false;
    } else if (ch == L'\\') {
      escape = true;
    } else {
      out.push_back(ch);
    }
  }
  if (escape) out.push_back(L'\\');
  return UnicodeString(out);
}

bool ParseRegAssignment(const UnicodeString &line, UnicodeString &name, UnicodeString &value) {
  int equals = line.Pos(L'=');
  if (equals <= 0) return false;
  UnicodeString left = line.SubString(1, equals - 1).Trim();
  UnicodeString right = line.SubString(equals + 1, line.Length()).Trim();
  if (left == L"@") {
    name = L"@";
  } else if (left.Length() >= 2 && left[1] == L'"' && left[left.Length()] == L'"') {
    name = RegUnescape(left.SubString(2, left.Length() - 2));
  } else {
    return false;
  }
  if (right.Length() >= 2 && right[1] == L'"' && right[right.Length()] == L'"') {
    value = RegUnescape(right.SubString(2, right.Length() - 2));
    return true;
  }
  if (right.LowerCase().Pos(L"dword:") == 1) {
    UnicodeString hex = right.SubString(7, right.Length()).Trim();
    int parsed = 0;
    for (wchar_t ch : hex.str()) {
      int v = -1;
      if (ch >= L'0' && ch <= L'9') v = static_cast<int>(ch - L'0');
      else if (ch >= L'a' && ch <= L'f') v = static_cast<int>(ch - L'a' + 10);
      else if (ch >= L'A' && ch <= L'F') v = static_cast<int>(ch - L'A' + 10);
      if (v >= 0) parsed = (parsed << 4) | v;
    }
    value = IntToStr(parsed);
    return true;
  }
  if (right.LowerCase().Pos(L"hex:") == 1) {
    value = right;
    return true;
  }
  value = right;
  return true;
}

#ifdef _WIN32
bool SplitWinRoot(const UnicodeString &keyPath, HKEY &root, std::wstring &subKey) {
  const std::wstring path = keyPath.str();
  const struct { const wchar_t *name; HKEY root; } roots[] = {
    {L"HKEY_CURRENT_USER\\", HKEY_CURRENT_USER}, {L"HKCU\\", HKEY_CURRENT_USER},
    {L"HKEY_LOCAL_MACHINE\\", HKEY_LOCAL_MACHINE}, {L"HKLM\\", HKEY_LOCAL_MACHINE},
    {L"HKEY_CLASSES_ROOT\\", HKEY_CLASSES_ROOT}, {L"HKCR\\", HKEY_CLASSES_ROOT}
  };
  for (const auto &candidate : roots) {
    const std::wstring prefix(candidate.name);
    if (path.rfind(prefix, 0) == 0) {
      root = candidate.root;
      subKey = path.substr(prefix.size());
      return true;
    }
  }
  return false;
}
#endif

} // namespace

bool TRegistry::GetKey(const UnicodeString &keyPath, const UnicodeString &valueName, UnicodeString &value) const {
  DebugLogLine(L"TRACE", L"registry-get", keyPath + L"::" + valueName);
#ifdef _WIN32
  HKEY root = nullptr;
  std::wstring subKey;
  if (!SplitWinRoot(keyPath, root, subKey)) { DebugLogLine(L"WARN", L"registry-get-invalid-root", keyPath); return false; }
  HKEY handle = nullptr;
  if (RegOpenKeyExW(root, subKey.c_str(), 0, KEY_READ, &handle) != ERROR_SUCCESS) { DebugLogLine(L"WARN", L"registry-get-open-failed", keyPath); return false; }
  DWORD type = 0;
  DWORD bytes = 0;
  const std::wstring valueNameW = valueName == L"@" ? std::wstring() : valueName.str();
  LONG rc = RegQueryValueExW(handle, valueNameW.empty() ? nullptr : valueNameW.c_str(), nullptr, &type, nullptr, &bytes);
  if (rc != ERROR_SUCCESS) { RegCloseKey(handle); return false; }
  if (type == REG_SZ || type == REG_EXPAND_SZ) {
    std::wstring buffer(bytes / sizeof(wchar_t), L'\0');
    rc = RegQueryValueExW(handle, valueNameW.empty() ? nullptr : valueNameW.c_str(), nullptr, &type, reinterpret_cast<LPBYTE>(buffer.data()), &bytes);
    RegCloseKey(handle);
    if (rc != ERROR_SUCCESS) return false;
    while (!buffer.empty() && buffer.back() == L'\0') buffer.pop_back();
    value = UnicodeString(buffer);
    DebugLogLine(L"TRACE", L"registry-get-ok", keyPath + L"::" + valueName);
    return true;
  }
  if (type == REG_DWORD && bytes == sizeof(DWORD)) {
    DWORD dword = 0;
    rc = RegQueryValueExW(handle, valueNameW.empty() ? nullptr : valueNameW.c_str(), nullptr, &type, reinterpret_cast<LPBYTE>(&dword), &bytes);
    RegCloseKey(handle);
    if (rc != ERROR_SUCCESS) return false;
    value = IntToStr(static_cast<int>(dword));
    DebugLogLine(L"TRACE", L"registry-get-ok", keyPath + L"::" + valueName);
    return true;
  }
  RegCloseKey(handle);
  return false;
#else
  (void)keyPath; (void)valueName; (void)value;
  return false;
#endif
}

bool TRegistry::SetKey(const UnicodeString &keyPath, const UnicodeString &valueName, const UnicodeString &value) const {
  DebugLogLine(L"TRACE", L"registry-set", keyPath + L"::" + valueName);
#ifdef _WIN32
  HKEY root = nullptr;
  std::wstring subKey;
  if (!SplitWinRoot(keyPath, root, subKey)) return false;
  HKEY handle = nullptr;
  DWORD disposition = 0;
  if (RegCreateKeyExW(root, subKey.c_str(), 0, nullptr, 0, KEY_WRITE, nullptr, &handle, &disposition) != ERROR_SUCCESS) return false;
  (void)disposition;
  const std::wstring valueNameW = valueName == L"@" ? std::wstring() : valueName.str();
  const std::wstring valueW = value.str();
  const DWORD bytes = static_cast<DWORD>((valueW.size() + 1) * sizeof(wchar_t));
  const LONG rc = RegSetValueExW(handle, valueNameW.empty() ? nullptr : valueNameW.c_str(), 0, REG_SZ, reinterpret_cast<const BYTE *>(valueW.c_str()), bytes);
  RegCloseKey(handle);
  return rc == ERROR_SUCCESS;
#else
  (void)keyPath; (void)valueName; (void)value;
  return false;
#endif
}

TRegistry::SectionMap TRegistry::LoadRegExport(const std::filesystem::path &path) {
  DebugLogLine(L"INFO", L"registry-export-load-start", UTF8ToString(ByteString(path.generic_string())));
  SectionMap sections;
  const UnicodeString text = DecodeRegFileText(ReadAllBytes(path));
  UnicodeString current;
  std::wstringstream ss(text.str());
  std::wstring raw;
  while (std::getline(ss, raw)) {
    UnicodeString line = TrimLine(UnicodeString(raw));
    if (line.IsEmpty() || line[1] == L';') continue;
    if (line[1] == L'[' && line[line.Length()] == L']') {
      current = NormalizeRegSectionPath(line.SubString(2, line.Length() - 2));
      DebugLogLine(L"TRACE", L"registry-export-section", current);
      sections[current];
      continue;
    }
    if (current.IsEmpty()) continue;
    UnicodeString name;
    UnicodeString value;
    if (ParseRegAssignment(line, name, value)) {
      DebugLogLine(L"TRACE", L"registry-export-value", current + L"::" + name + L"=" + (name.LowerCase().Pos(L"password") > 0 ? UnicodeString(L"<secret-or-present>") : value));
      sections[current][name] = value;
    }
  }
  DebugLogLine(L"INFO", L"registry-export-load-done", UTF8ToString(ByteString(path.generic_string())) + L" sections=" + IntToStr(static_cast<int>(sections.size())));
  return sections;
}

std::vector<UnicodeString> TRegistry::SubKeys(const UnicodeString &keyPath) {
  std::vector<UnicodeString> result;
  DebugLogLine(L"INFO", L"registry-subkeys-start", keyPath);
#ifdef _WIN32
  HKEY root = nullptr;
  std::wstring subKey;
  if (!SplitWinRoot(keyPath, root, subKey)) {
    DebugLogLine(L"WARN", L"registry-subkeys-invalid-root", keyPath);
    return result;
  }
  HKEY handle = nullptr;
  if (RegOpenKeyExW(root, subKey.c_str(), 0, KEY_READ, &handle) != ERROR_SUCCESS) {
    DebugLogLine(L"WARN", L"registry-subkeys-open-failed", keyPath);
    return result;
  }
  DWORD index = 0;
  wchar_t name[512];
  DWORD nameLen = static_cast<DWORD>(sizeof(name) / sizeof(name[0]));
  while (RegEnumKeyExW(handle, index, name, &nameLen, nullptr, nullptr, nullptr, nullptr) == ERROR_SUCCESS) {
    result.emplace_back(std::wstring(name, nameLen));
    ++index;
    nameLen = static_cast<DWORD>(sizeof(name) / sizeof(name[0]));
  }
  RegCloseKey(handle);
#else
  (void)keyPath;
#endif
  DebugLogLine(L"INFO", L"registry-subkeys-done", keyPath + L" count=" + IntToStr(static_cast<int>(result.size())));
  return result;
}

std::vector<UnicodeString> TRegistry::SubKeys(const SectionMap &sections, const UnicodeString &keyPathPrefix) {
  std::vector<UnicodeString> result;
  const UnicodeString normalizedPrefix = NormalizeRegSectionPath(keyPathPrefix);
  const UnicodeString prefix = normalizedPrefix + L"\\";
  DebugLogLine(L"TRACE", L"registry-export-subkeys-start", keyPathPrefix + L" sections=" + IntToStr(static_cast<int>(sections.size())));
  for (const auto &section : sections) {
    const UnicodeString normalizedSection = NormalizeRegSectionPath(section.first);
    DebugLogLine(L"TRACE", L"registry-export-subkeys-check", normalizedSection);
    if (normalizedSection.Pos(prefix) != 1) continue;
    UnicodeString tail = normalizedSection.SubString(prefix.Length() + 1, normalizedSection.Length()).Trim();
    if (!tail.IsEmpty() && tail.Pos(L"\\") == 0) {
      DebugLogLine(L"TRACE", L"registry-export-subkey-match", keyPathPrefix + L" -> " + tail);
      result.push_back(tail);
    }
  }
  DebugLogLine(L"INFO", L"registry-export-subkeys-done", keyPathPrefix + L" count=" + IntToStr(static_cast<int>(result.size())));
  return result;
}

bool TRegistry::GetExportValue(const SectionMap &sections, const UnicodeString &keyPath, const UnicodeString &valueName, UnicodeString &value) {
  const UnicodeString normalized = NormalizeRegSectionPath(keyPath);
  DebugLogLine(L"TRACE", L"registry-export-get", normalized + L"::" + valueName);
  auto section = sections.find(normalized);
  if (section == sections.end()) { DebugLogLine(L"WARN", L"registry-export-get-section-missing", normalized); return false; }
  auto found = section->second.find(valueName);
  if (found == section->second.end()) { DebugLogLine(L"WARN", L"registry-export-get-value-missing", normalized + L"::" + valueName); return false; }
  value = found->second;
  DebugLogLine(L"TRACE", L"registry-export-get-ok", normalized + L"::" + valueName + L"=" + (valueName.LowerCase().Pos(L"password") > 0 ? UnicodeString(L"<secret-or-present>") : value));
  return true;
}

} // namespace linscp
