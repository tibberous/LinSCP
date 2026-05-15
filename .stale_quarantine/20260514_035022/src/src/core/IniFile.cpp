// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/IniFile.h"

#include <algorithm>
#include <cstdlib>
#include <fstream>

namespace linscp {

TIniFile::TIniFile() : FSearchPaths(DefaultSearchPaths()) {}

TIniFile::TIniFile(std::vector<std::filesystem::path> searchPaths) : FSearchPaths(std::move(searchPaths)) {
  if (FSearchPaths.empty()) {
    FSearchPaths = DefaultSearchPaths();
  }
}

TIniFile::TIniFile(const std::filesystem::path &localPath) : FSearchPaths({localPath}) {}

std::vector<std::filesystem::path> TIniFile::DefaultSearchPaths() {
  std::vector<std::filesystem::path> paths;
  const auto pushUnique = [&paths](const std::filesystem::path &path) {
    if (path.empty()) return;
    if (std::find(paths.begin(), paths.end(), path) == paths.end()) paths.push_back(path);
  };

  const char *explicitConfig = std::getenv("LINSCP_CONFIG_PATH");
  if (explicitConfig != nullptr && *explicitConfig != '\0') pushUnique(std::filesystem::path(explicitConfig));

  const char *xdg = std::getenv("XDG_CONFIG_HOME");
  if (xdg != nullptr && *xdg != '\0') pushUnique(std::filesystem::path(xdg) / "linscp" / "config.ini");

  const char *home = std::getenv("HOME");
  if (home != nullptr && *home != '\0') pushUnique(std::filesystem::path(home) / ".config" / "linscp" / "config.ini");

  pushUnique(std::filesystem::path("config.ini"));
  pushUnique(std::filesystem::path("dist/etc/config.ini"));
  const char *systemConfig = std::getenv("LINSCP_SYSTEM_CONFIG_PATH");
  pushUnique((systemConfig != nullptr && *systemConfig != '\0') ? std::filesystem::path(systemConfig) : std::filesystem::path("/etc/linscp/config.ini"));
  return paths;
}

void TIniFile::SetSearchPaths(std::vector<std::filesystem::path> searchPaths) {
  FSearchPaths = searchPaths.empty() ? DefaultSearchPaths() : std::move(searchPaths);
}

std::string TIniFile::Narrow(const UnicodeString &value) { return ByteString(value).str(); }
UnicodeString TIniFile::Widen(const std::string &value) { return UTF8ToString(ByteString(value)); }

std::string TIniFile::TrimAscii(const std::string &value) {
  size_t first = 0;
  while (first < value.size() && (value[first] == ' ' || value[first] == '\t' || value[first] == '\r' || value[first] == '\n')) {
    ++first;
  }
  size_t last = value.size();
  while (last > first && (value[last - 1] == ' ' || value[last - 1] == '\t' || value[last - 1] == '\r' || value[last - 1] == '\n')) {
    --last;
  }
  return value.substr(first, last - first);
}

void TIniFile::LoadPath(const std::filesystem::path &path, Sections &data) {
  std::ifstream input(path);
  if (!input.good()) {
    return;
  }
  UnicodeString section;
  std::string line;
  while (std::getline(input, line)) {
    line = TrimAscii(line);
    if (line.empty() || line[0] == ';' || line[0] == '#') {
      continue;
    }
    if (line.front() == '[' && line.back() == ']') {
      section = Widen(TrimAscii(line.substr(1, line.size() - 2)));
      data[section];
      continue;
    }
    const size_t eq = line.find('=');
    if (eq == std::string::npos) {
      continue;
    }
    const UnicodeString name = Widen(TrimAscii(line.substr(0, eq)));
    const UnicodeString value = Widen(TrimAscii(line.substr(eq + 1)));
    if (!name.IsEmpty()) {
      data[section][name] = value;
    }
  }
}

bool TIniFile::Load() {
  FData.clear();
  bool loaded = false;
  for (auto it = FSearchPaths.rbegin(); it != FSearchPaths.rend(); ++it) {
    if (std::filesystem::exists(*it)) {
      loaded = true;
    }
    LoadPath(*it, FData);
  }
  return loaded;
}

void TIniFile::Save() const {
  const std::filesystem::path &path = WritePath();
  if (path.has_parent_path()) {
    std::filesystem::create_directories(path.parent_path());
  }
  std::ofstream output(path, std::ios::trunc);
  if (!output.good()) {
    throw Exception(UnicodeString(L"Unable to write INI file: ") + Widen(path.string()));
  }
  output << "; LinSCP configuration\n";
  output << "; Highest-priority writable config is saved here. System DB config lives in /etc/linscp/config.ini for installed builds.\n\n";
  for (const auto &section : FData) {
    if (!section.first.IsEmpty()) {
      output << '[' << Narrow(section.first) << "]\n";
    }
    for (const auto &entry : section.second) {
      output << Narrow(entry.first) << '=' << Narrow(entry.second) << "\n";
    }
    output << "\n";
  }
}

void TIniFile::Clear() { FData.clear(); }
bool TIniFile::SectionExists(const UnicodeString &section) const { return FData.find(section) != FData.end(); }

bool TIniFile::ValueExists(const UnicodeString &section, const UnicodeString &name) const {
  auto foundSection = FData.find(section);
  return foundSection != FData.end() && foundSection->second.find(name) != foundSection->second.end();
}

void TIniFile::GetSectionNames(TStrings *strings) const {
  if (strings == nullptr) {
    return;
  }
  for (const auto &section : FData) {
    if (!section.first.IsEmpty()) {
      strings->Add(section.first);
    }
  }
}

void TIniFile::GetValueNames(const UnicodeString &section, TStrings *strings) const {
  if (strings == nullptr) {
    return;
  }
  auto foundSection = FData.find(section);
  if (foundSection == FData.end()) {
    return;
  }
  for (const auto &entry : foundSection->second) {
    strings->Add(entry.first);
  }
}

UnicodeString TIniFile::ReadString(const UnicodeString &section, const UnicodeString &name, const UnicodeString &fallback) const {
  auto foundSection = FData.find(section);
  if (foundSection == FData.end()) {
    return fallback;
  }
  auto foundValue = foundSection->second.find(name);
  return foundValue == foundSection->second.end() ? fallback : foundValue->second;
}

int TIniFile::ReadInteger(const UnicodeString &section, const UnicodeString &name, int fallback) const {
  return StrToIntDef(ReadString(section, name, IntToStr(fallback)), fallback);
}

long long TIniFile::ReadInt64(const UnicodeString &section, const UnicodeString &name, long long fallback) const {
  try {
    size_t parsed = 0;
    const std::wstring value = ReadString(section, name, UnicodeString(std::to_wstring(fallback))).str();
    const long long parsedValue = std::stoll(value, &parsed, 10);
    return parsed == value.size() ? parsedValue : fallback;
  } catch (...) {
    return fallback;
  }
}

bool TIniFile::IsTruthy(const UnicodeString &value, bool fallback) {
  const UnicodeString text = value.Trim().LowerCase();
  if (text == L"1" || text == L"true" || text == L"yes" || text == L"on") {
    return true;
  }
  if (text == L"0" || text == L"false" || text == L"no" || text == L"off") {
    return false;
  }
  return fallback;
}

bool TIniFile::ReadBool(const UnicodeString &section, const UnicodeString &name, bool fallback) const {
  return IsTruthy(ReadString(section, name, fallback ? L"1" : L"0"), fallback);
}

double TIniFile::ReadFloat(const UnicodeString &section, const UnicodeString &name, double fallback) const {
  try {
    size_t parsed = 0;
    const std::wstring value = ReadString(section, name, UnicodeString(std::to_wstring(fallback))).str();
    const double parsedValue = std::stod(value, &parsed);
    return parsed == value.size() ? parsedValue : fallback;
  } catch (...) {
    return fallback;
  }
}

void TIniFile::WriteString(const UnicodeString &section, const UnicodeString &name, const UnicodeString &value) { FData[section][name] = value; }
void TIniFile::WriteInteger(const UnicodeString &section, const UnicodeString &name, int value) { WriteString(section, name, IntToStr(value)); }
void TIniFile::WriteInt64(const UnicodeString &section, const UnicodeString &name, long long value) { WriteString(section, name, UnicodeString(std::to_wstring(value))); }
void TIniFile::WriteBool(const UnicodeString &section, const UnicodeString &name, bool value) { WriteString(section, name, value ? L"1" : L"0"); }
void TIniFile::WriteFloat(const UnicodeString &section, const UnicodeString &name, double value) { WriteString(section, name, UnicodeString(std::to_wstring(value))); }
bool TIniFile::DeleteSection(const UnicodeString &section) { return FData.erase(section) > 0; }

bool TIniFile::DeleteValue(const UnicodeString &section, const UnicodeString &name) {
  auto foundSection = FData.find(section);
  return foundSection != FData.end() && foundSection->second.erase(name) > 0;
}

} // namespace linscp
