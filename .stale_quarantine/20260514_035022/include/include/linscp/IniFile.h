#pragma once

#include "linscp/Compat.h"

#include <filesystem>
#include <map>
#include <vector>

namespace linscp {

class TIniFile : public TObject {
public:
  using Section = std::map<UnicodeString, UnicodeString>;
  using Sections = std::map<UnicodeString, Section>;

  TIniFile();
  explicit TIniFile(std::vector<std::filesystem::path> searchPaths);
  explicit TIniFile(const std::filesystem::path &localPath);

  static std::vector<std::filesystem::path> DefaultSearchPaths();

  const std::vector<std::filesystem::path> &SearchPaths() const { return FSearchPaths; }
  const std::filesystem::path &WritePath() const { return FSearchPaths.front(); }
  const Sections &Data() const { return FData; }

  void SetSearchPaths(std::vector<std::filesystem::path> searchPaths);
  bool Load();
  void Save() const;
  void Clear();

  bool SectionExists(const UnicodeString &section) const;
  bool ValueExists(const UnicodeString &section, const UnicodeString &name) const;
  void GetSectionNames(TStrings *strings) const;
  void GetValueNames(const UnicodeString &section, TStrings *strings) const;

  UnicodeString ReadString(const UnicodeString &section, const UnicodeString &name, const UnicodeString &fallback) const;
  int ReadInteger(const UnicodeString &section, const UnicodeString &name, int fallback) const;
  long long ReadInt64(const UnicodeString &section, const UnicodeString &name, long long fallback) const;
  bool ReadBool(const UnicodeString &section, const UnicodeString &name, bool fallback) const;
  double ReadFloat(const UnicodeString &section, const UnicodeString &name, double fallback) const;

  void WriteString(const UnicodeString &section, const UnicodeString &name, const UnicodeString &value);
  void WriteInteger(const UnicodeString &section, const UnicodeString &name, int value);
  void WriteInt64(const UnicodeString &section, const UnicodeString &name, long long value);
  void WriteBool(const UnicodeString &section, const UnicodeString &name, bool value);
  void WriteFloat(const UnicodeString &section, const UnicodeString &name, double value);

  bool DeleteSection(const UnicodeString &section);
  bool DeleteValue(const UnicodeString &section, const UnicodeString &name);

private:
  std::vector<std::filesystem::path> FSearchPaths;
  Sections FData;

  static std::string Narrow(const UnicodeString &value);
  static UnicodeString Widen(const std::string &value);
  static std::string TrimAscii(const std::string &value);
  static bool IsTruthy(const UnicodeString &value, bool fallback);
  static void LoadPath(const std::filesystem::path &path, Sections &data);
};

} // namespace linscp
