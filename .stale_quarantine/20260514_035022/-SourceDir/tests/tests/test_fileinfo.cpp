#include "linscp/FileInfo.h"

#include <iostream>

using namespace linscp;

int main() {
  if (CalculateCompoundVersion(5, 21, 8) != 521080000) {
    return 1;
  }
  if (ZeroBuildNumber(521081234) != 521080000) {
    return 2;
  }
  if (StrToCompoundVersion(L"5.21.8") != 521080000) {
    return 3;
  }
  if (CompareVersion(L"5.21.8", L"5.21.7") <= 0) {
    return 4;
  }
  if (CompareVersion(L"5.21", L"5.21.0") != 0) {
    return 5;
  }
  if (GetFileInfoString(nullptr, TTranslation{}, L"CompanyName", true) != UnicodeString()) {
    return 6;
  }
  bool threw = false;
  try {
    GetFixedFileInfo(nullptr);
  } catch (const Exception &) {
    threw = true;
  }
  if (!threw) {
    return 7;
  }
  std::cout << "LinSCP FileInfo port smoke test passed\n";
  return 0;
}
