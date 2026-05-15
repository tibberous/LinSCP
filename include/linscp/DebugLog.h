#pragma once

#include "linscp/Compat.h"

#include <chrono>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <mutex>
#include <sstream>
#include <string>

namespace linscp {

inline std::filesystem::path DebugLogPath() {
  const char *explicitPath = std::getenv("LINSCP_DEBUG_LOG");
  if (explicitPath != nullptr && *explicitPath != '\0') return std::filesystem::path(explicitPath);
  std::error_code ec;
  const std::filesystem::path cwd = std::filesystem::current_path(ec);
  if (!ec && !cwd.empty()) return cwd / "debug.log";
  return std::filesystem::path("debug.log");
}

inline std::string DebugLogTimestamp() {
  const auto now = std::chrono::system_clock::now();
  const std::time_t time = std::chrono::system_clock::to_time_t(now);
  std::tm tm{};
#if defined(_WIN32)
  localtime_s(&tm, &time);
#else
  localtime_r(&time, &tm);
#endif
  std::ostringstream out;
  out << std::put_time(&tm, "%Y-%m-%d %H:%M:%S");
  return out.str();
}

inline std::string DebugLogMaskSecrets(std::string text) {
  const std::string needles[] = {"password=", "Password=", "plainPassword=", "PlainPassword=", "EncryptedPassword=", "--password ", "--plain-password ", "--password-file ", "password:", "Password:"};
  for (const std::string &needle : needles) {
    size_t pos = 0;
    while ((pos = text.find(needle, pos)) != std::string::npos) {
      const size_t valueStart = pos + needle.size();
      size_t valueEnd = text.find_first_of(" \t\r\n|;&", valueStart);
      if (valueEnd == std::string::npos) valueEnd = text.size();
      if (valueEnd > valueStart) text.replace(valueStart, valueEnd - valueStart, "<secret>");
      pos = valueStart + 8;
    }
  }
  return text;
}

inline void DebugLogLine(const UnicodeString &level, const UnicodeString &message, const UnicodeString &context = UnicodeString()) {
  static std::mutex mutex;
  std::lock_guard<std::mutex> lock(mutex);
  try {
    const std::filesystem::path path = DebugLogPath();
    if (path.has_parent_path()) std::filesystem::create_directories(path.parent_path());
    std::ofstream out(path, std::ios::app);
    if (!out) return;
    std::string line = DebugLogTimestamp() + " [" + ByteString(level).str() + "] " + ByteString(message).str();
    if (!context.IsEmpty()) line += " | " + ByteString(context).str();
    out << DebugLogMaskSecrets(line) << '\n';
  } catch (...) {
    // Debug logging must never break the transfer client.
  }
}

inline void DebugLogLine(const char *level, const std::string &message, const std::string &context = std::string()) {
  DebugLogLine(UTF8ToString(ByteString(level == nullptr ? "INFO" : level)), UTF8ToString(ByteString(message)), UTF8ToString(ByteString(context)));
}

} // namespace linscp
