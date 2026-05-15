#pragma once

#include "linscp/Compat.h"

#include <filesystem>
#include <map>
#include <vector>

namespace linscp {

class TRegistry : public TObject {
public:
  using ValueMap = std::map<UnicodeString, UnicodeString>;
  using SectionMap = std::map<UnicodeString, ValueMap>;

  bool GetKey(const UnicodeString &keyPath, const UnicodeString &valueName, UnicodeString &value) const;
  bool SetKey(const UnicodeString &keyPath, const UnicodeString &valueName, const UnicodeString &value) const;

  static SectionMap LoadRegExport(const std::filesystem::path &path);
  static std::vector<UnicodeString> SubKeys(const UnicodeString &keyPath);
  static std::vector<UnicodeString> SubKeys(const SectionMap &sections, const UnicodeString &keyPathPrefix);
  static bool GetExportValue(const SectionMap &sections, const UnicodeString &keyPath, const UnicodeString &valueName, UnicodeString &value);
};

} // namespace linscp
