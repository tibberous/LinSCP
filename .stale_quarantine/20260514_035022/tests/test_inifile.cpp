#include "linscp/HierarchicalStorage.h"
#include "linscp/IniFile.h"
#include "linscp/Interface.h"

#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

using namespace linscp;
namespace fs = std::filesystem;

static void require(bool ok, const char *message) {
  if (!ok) {
    throw std::runtime_error(message);
  }
}

static void writeFile(const fs::path &path, const std::string &body) {
  if (path.has_parent_path()) {
    fs::create_directories(path.parent_path());
  }
  std::ofstream out(path, std::ios::trunc);
  out << body;
}

static std::string readFile(const fs::path &path) {
  std::ifstream input(path);
  return std::string((std::istreambuf_iterator<char>(input)), std::istreambuf_iterator<char>());
}

int main() {
  const fs::path oldCwd = fs::current_path();
  const fs::path temp = oldCwd / "build" / "test_inifile_runtime";
  fs::remove_all(temp);
  fs::create_directories(temp / "dist" / "etc");

  writeFile(temp / "dist" / "etc" / "config.ini",
            "; fallback config\n[Sftp]\nHost=dist.example\nPort=22\nFallbackOnly=yes\n");
  writeFile(temp / "config.ini",
            "; local config\n[Sftp]\nHost=local.example\nPort=2200\n");

  TIniFile layered({temp / "config.ini", temp / "dist" / "etc" / "config.ini"});
  require(layered.Load(), "layered INI should load at least one config file");
  require(layered.ReadString(L"Sftp", L"Host", L"") == L"local.example", "local config should override fallback config");
  require(layered.ReadInteger(L"Sftp", L"Port", 0) == 2200, "local integer should override fallback integer");
  require(layered.ReadBool(L"Sftp", L"FallbackOnly", false), "missing local key should fall back to packaged/etc key");

  fs::current_path(temp);
  TRegistryStorage registry(GetRegistryKey());
  require(registry.OpenRootKey(false), "registry storage should open root using INI backend");
  require(registry.OpenSubKey(L"Sftp", false), "registry-to-INI storage should find fallback/local section");
  require(registry.ReadString(L"Host", L"") == L"local.example", "registry-to-INI should preserve local-first read order");
  require(registry.ReadBool(L"FallbackOnly", false), "registry-to-INI should still read fallback values");
  registry.WriteString(L"Saved", L"yes");
  registry.Flush();
  registry.CloseAll();
  fs::current_path(oldCwd);

  const std::string saved = readFile(temp / "config.ini");
  require(saved.find("Saved=yes") != std::string::npos, "writes should persist to local config.ini");
  require(saved.find("FallbackOnly=yes") != std::string::npos, "flush should carry fallback values into local config snapshot");

  fs::remove_all(temp);
  std::cout << "LinSCP INI registry-storage smoke test passed\n";
  return 0;
}
