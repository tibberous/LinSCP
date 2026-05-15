#pragma once

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <cwctype>
#include <map>
#include <typeinfo>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace linscp {

class UnicodeString {
public:
  UnicodeString() = default;
  UnicodeString(const wchar_t *value) : value_(value ? value : L"") {}
  UnicodeString(const wchar_t *value, int length) : value_(value && length > 0 ? std::wstring(value, static_cast<size_t>(length)) : std::wstring()) {}
  UnicodeString(wchar_t value) : value_(1, value) {}
  UnicodeString(const std::wstring &value) : value_(value) {}
  UnicodeString(std::wstring &&value) : value_(std::move(value)) {}
  UnicodeString(const std::string &value) : UnicodeString(value.c_str()) {}

  UnicodeString(const char *value) {
    if (value != nullptr) {
      while (*value != '\0') {
        value_.push_back(static_cast<unsigned char>(*value));
        ++value;
      }
    }
  }

  int Length() const { return static_cast<int>(value_.size()); }
  bool IsEmpty() const { return value_.empty(); }
  const wchar_t *c_str() const { return value_.c_str(); }
  const std::wstring &str() const { return value_; }

  void SetLength(int length) {
    if (length < 0) {
      throw std::out_of_range("UnicodeString::SetLength received a negative length");
    }
    value_.resize(static_cast<size_t>(length));
  }

  wchar_t operator[](int oneBasedIndex) const {
    if (oneBasedIndex < 1 || oneBasedIndex > Length()) {
      throw std::out_of_range("UnicodeString index is out of range");
    }
    return value_[static_cast<size_t>(oneBasedIndex - 1)];
  }

  wchar_t &operator[](int oneBasedIndex) {
    if (oneBasedIndex < 1 || oneBasedIndex > Length()) {
      throw std::out_of_range("UnicodeString index is out of range");
    }
    return value_[static_cast<size_t>(oneBasedIndex - 1)];
  }

  UnicodeString SubString(int oneBasedStart, int count) const {
    if (count <= 0 || oneBasedStart > Length()) {
      return UnicodeString();
    }
    if (oneBasedStart < 1) {
      oneBasedStart = 1;
    }
    return UnicodeString(value_.substr(static_cast<size_t>(oneBasedStart - 1), static_cast<size_t>(count)));
  }

  int Pos(wchar_t needle) const {
    const size_t pos = value_.find(needle);
    return pos == std::wstring::npos ? 0 : static_cast<int>(pos + 1);
  }

  int Pos(const UnicodeString &needle) const {
    const size_t pos = value_.find(needle.value_);
    return pos == std::wstring::npos ? 0 : static_cast<int>(pos + 1);
  }

  int LastDelimiter(const UnicodeString &delimiters) const {
    const size_t pos = value_.find_last_of(delimiters.value_);
    return pos == std::wstring::npos ? 0 : static_cast<int>(pos + 1);
  }

  int LastDelimiter(wchar_t delimiter) const {
    const size_t pos = value_.find_last_of(delimiter);
    return pos == std::wstring::npos ? 0 : static_cast<int>(pos + 1);
  }

  bool IsDelimiter(const UnicodeString &delimiters, int oneBasedIndex) const {
    if (oneBasedIndex < 1 || oneBasedIndex > Length()) {
      return false;
    }
    return delimiters.value_.find((*this)[oneBasedIndex]) != std::wstring::npos;
  }

  UnicodeString LowerCase() const {
    std::wstring out = value_;
    std::transform(out.begin(), out.end(), out.begin(), [](wchar_t ch) {
      return static_cast<wchar_t>(std::towlower(ch));
    });
    return UnicodeString(std::move(out));
  }

  UnicodeString UpperCase() const {
    std::wstring out = value_;
    std::transform(out.begin(), out.end(), out.begin(), [](wchar_t ch) {
      return static_cast<wchar_t>(std::towupper(ch));
    });
    return UnicodeString(std::move(out));
  }

  UnicodeString TrimRight() const {
    std::wstring out = value_;
    while (!out.empty() && std::iswspace(out.back())) {
      out.pop_back();
    }
    return UnicodeString(std::move(out));
  }

  UnicodeString TrimLeft() const {
    std::wstring out = value_;
    size_t first = 0;
    while (first < out.size() && std::iswspace(out[first])) {
      ++first;
    }
    out.erase(0, first);
    return UnicodeString(std::move(out));
  }

  UnicodeString Trim() const { return TrimLeft().TrimRight(); }

  void Delete(int oneBasedStart, int count) {
    if (count <= 0 || oneBasedStart > Length()) {
      return;
    }
    if (oneBasedStart < 1) {
      oneBasedStart = 1;
    }
    value_.erase(static_cast<size_t>(oneBasedStart - 1), static_cast<size_t>(count));
  }

  void Insert(const UnicodeString &text, int oneBasedIndex) {
    if (oneBasedIndex < 1) {
      oneBasedIndex = 1;
    }
    if (oneBasedIndex > Length() + 1) {
      oneBasedIndex = Length() + 1;
    }
    value_.insert(static_cast<size_t>(oneBasedIndex - 1), text.str());
  }

  void Insert(wchar_t ch, int oneBasedIndex) { Insert(UnicodeString(ch), oneBasedIndex); }

  void Unique() {}

  int CompareIC(const UnicodeString &other) const {
    const std::wstring left = LowerCase().str();
    const std::wstring right = other.LowerCase().str();
    if (left < right) {
      return -1;
    }
    if (left > right) {
      return 1;
    }
    return 0;
  }

  UnicodeString &operator=(const wchar_t *value) {
    value_ = value ? value : L"";
    return *this;
  }

  UnicodeString &operator+=(const UnicodeString &other) {
    value_ += other.value_;
    return *this;
  }

  UnicodeString &operator+=(wchar_t ch) {
    value_.push_back(ch);
    return *this;
  }

private:
  std::wstring value_;
};

inline UnicodeString operator+(const UnicodeString &left, const UnicodeString &right) {
  return UnicodeString(left.str() + right.str());
}

inline UnicodeString operator+(const wchar_t *left, const UnicodeString &right) {
  return UnicodeString(left) + right;
}

inline UnicodeString operator+(const UnicodeString &left, const wchar_t *right) {
  return left + UnicodeString(right);
}

inline bool operator==(const UnicodeString &left, const UnicodeString &right) {
  return left.str() == right.str();
}

inline bool operator!=(const UnicodeString &left, const UnicodeString &right) {
  return !(left == right);
}

inline bool operator<(const UnicodeString &left, const UnicodeString &right) {
  return left.str() < right.str();
}

inline bool SameStr(const UnicodeString &left, const UnicodeString &right) {
  return left == right;
}

inline bool SameText(const UnicodeString &left, const UnicodeString &right) {
  return left.LowerCase() == right.LowerCase();
}

inline bool EndsStr(wchar_t suffix, const UnicodeString &text) {
  return !text.IsEmpty() && text[text.Length()] == suffix;
}

inline bool IsLetter(wchar_t ch) {
  return std::iswalpha(ch) != 0;
}


using Integer = int;
using Word = std::uint16_t;
using DWORD = std::uint32_t;
using Byte = std::uint8_t;
using TDateTime = double;

inline bool FLAGSET(int value, int flag) { return (value & flag) == flag; }

class ByteString {
public:
  ByteString() = default;
  ByteString(const char *value) : value_(value ? value : "") {}
  ByteString(const std::string &value) : value_(value) {}
  ByteString(std::string &&value) : value_(std::move(value)) {}
  explicit ByteString(const UnicodeString &value) {
    for (wchar_t ch : value.str()) {
      if (ch <= 0x7F) {
        value_.push_back(static_cast<char>(ch));
      } else if (ch <= 0x7FF) {
        value_.push_back(static_cast<char>(0xC0 | ((ch >> 6) & 0x1F)));
        value_.push_back(static_cast<char>(0x80 | (ch & 0x3F)));
      } else {
        value_.push_back(static_cast<char>(0xE0 | ((ch >> 12) & 0x0F)));
        value_.push_back(static_cast<char>(0x80 | ((ch >> 6) & 0x3F)));
        value_.push_back(static_cast<char>(0x80 | (ch & 0x3F)));
      }
    }
  }

  int Length() const { return static_cast<int>(value_.size()); }
  bool IsEmpty() const { return value_.empty(); }
  const char *c_str() const { return value_.c_str(); }
  const std::string &str() const { return value_; }
  std::string &mutable_str() { return value_; }

  char operator[](int oneBasedIndex) const {
    if (oneBasedIndex < 1 || oneBasedIndex > Length()) {
      throw std::out_of_range("ByteString index is out of range");
    }
    return value_[static_cast<size_t>(oneBasedIndex - 1)];
  }

  char &operator[](int oneBasedIndex) {
    if (oneBasedIndex < 1 || oneBasedIndex > Length()) {
      throw std::out_of_range("ByteString index is out of range");
    }
    return value_[static_cast<size_t>(oneBasedIndex - 1)];
  }

  int Pos(char needle) const {
    const size_t pos = value_.find(needle);
    return pos == std::string::npos ? 0 : static_cast<int>(pos + 1);
  }

  int Pos(const ByteString &needle) const {
    const size_t pos = value_.find(needle.value_);
    return pos == std::string::npos ? 0 : static_cast<int>(pos + 1);
  }

  ByteString SubString(int oneBasedStart, int count) const {
    if (count <= 0 || oneBasedStart > Length()) {
      return ByteString();
    }
    if (oneBasedStart < 1) {
      oneBasedStart = 1;
    }
    return ByteString(value_.substr(static_cast<size_t>(oneBasedStart - 1), static_cast<size_t>(count)));
  }

  void Delete(int oneBasedStart, int count) {
    if (count <= 0 || oneBasedStart > Length()) {
      return;
    }
    if (oneBasedStart < 1) {
      oneBasedStart = 1;
    }
    value_.erase(static_cast<size_t>(oneBasedStart - 1), static_cast<size_t>(count));
  }

  void Insert(const ByteString &text, int oneBasedIndex) {
    if (oneBasedIndex < 1) {
      oneBasedIndex = 1;
    }
    if (oneBasedIndex > Length() + 1) {
      oneBasedIndex = Length() + 1;
    }
    value_.insert(static_cast<size_t>(oneBasedIndex - 1), text.str());
  }

  void Insert(char ch, int oneBasedIndex) { Insert(ByteString(std::string(1, ch)), oneBasedIndex); }

  ByteString &operator=(const char *value) {
    value_ = value ? value : "";
    return *this;
  }

  ByteString &operator+=(const ByteString &other) {
    value_ += other.value_;
    return *this;
  }

  ByteString &operator+=(char ch) {
    value_.push_back(ch);
    return *this;
  }

private:
  std::string value_;
};

inline ByteString operator+(const ByteString &left, const ByteString &right) {
  return ByteString(left.str() + right.str());
}

inline bool operator==(const ByteString &left, const ByteString &right) {
  return left.str() == right.str();
}

inline bool operator!=(const ByteString &left, const ByteString &right) {
  return !(left == right);
}

using RawByteString = ByteString;
using UTF8String = ByteString;
using AnsiString = ByteString;

inline UnicodeString UTF8ToString(const ByteString &value) {
  std::wstring out;
  const std::string &src = value.str();
  for (size_t i = 0; i < src.size();) {
    unsigned char ch = static_cast<unsigned char>(src[i]);
    if (ch < 0x80) {
      out.push_back(static_cast<wchar_t>(ch));
      ++i;
    } else if ((ch & 0xE0) == 0xC0 && i + 1 < src.size()) {
      wchar_t wc = static_cast<wchar_t>(((ch & 0x1F) << 6) | (static_cast<unsigned char>(src[i + 1]) & 0x3F));
      out.push_back(wc);
      i += 2;
    } else if ((ch & 0xF0) == 0xE0 && i + 2 < src.size()) {
      wchar_t wc = static_cast<wchar_t>(((ch & 0x0F) << 12) |
                                        ((static_cast<unsigned char>(src[i + 1]) & 0x3F) << 6) |
                                        (static_cast<unsigned char>(src[i + 2]) & 0x3F));
      out.push_back(wc);
      i += 3;
    } else {
      out.push_back(L'?');
      ++i;
    }
  }
  return UnicodeString(std::move(out));
}

inline UnicodeString BytesToHex(const unsigned char *data, int length) {
  static const char *digits = "0123456789ABCDEF";
  std::wstring out;
  for (int index = 0; index < length; ++index) {
    unsigned char byte = data[index];
    out.push_back(static_cast<wchar_t>(digits[(byte >> 4) & 0x0F]));
    out.push_back(static_cast<wchar_t>(digits[byte & 0x0F]));
  }
  return UnicodeString(std::move(out));
}

inline int HexValue(char ch) {
  if (ch >= '0' && ch <= '9') return ch - '0';
  if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
  if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
  return -1;
}

inline RawByteString HexToBytes(const UnicodeString &hex) {
  std::string out;
  for (int index = 1; index + 1 <= hex.Length(); index += 2) {
    int high = HexValue(static_cast<char>(hex[index]));
    int low = HexValue(static_cast<char>(hex[index + 1]));
    if (high < 0 || low < 0) {
      throw std::invalid_argument("HexToBytes received non-hex input");
    }
    out.push_back(static_cast<char>((high << 4) | low));
  }
  return RawByteString(std::move(out));
}

inline int &RandomSeedValue() {
  static int seed = 0;
  return seed;
}

inline void Randomize() {
  RandomSeedValue() = static_cast<int>(std::chrono::high_resolution_clock::now().time_since_epoch().count() & 0x7fffffff);
}

int RandomInt(int limit);

int CompareLogicalText(const UnicodeString &left, const UnicodeString &right, bool caseInsensitive);
bool TryStrToInt(const UnicodeString &text, int &value);
int StrToInt(const UnicodeString &text);
int StrToIntDef(const UnicodeString &text, int fallback);
UnicodeString IntToStr(int value);
bool CutToken(UnicodeString &line, UnicodeString &token);
UnicodeString IntToHex(int value, int digits);
UnicodeString ByteToHex(unsigned char value);
UnicodeString CharToHex(wchar_t value);

template <typename T>
inline T Min(T left, T right) { return std::min(left, right); }

template <typename T>
inline int CompareValue(T left, T right) {
  if (left < right) return -1;
  if (left > right) return 1;
  return 0;
}

UnicodeString CutToChar(UnicodeString &text, wchar_t delimiter, bool trim);
void PackStr(UnicodeString &text);
extern const UnicodeString EmptyStr;

[[noreturn]] inline void NotImplemented() {
  throw std::logic_error("Not implemented in current LinSCP port pass");
}

#define DebugUsedParam(p) (void)(p)
#define DebugUsedParam2(p1, p2) do { (void)(p1); (void)(p2); } while (false)

struct VSFixedFileInfo {
  DWORD dwSignature = 0;
  DWORD dwStrucVersion = 0;
  DWORD dwFileVersionMS = 0;
  DWORD dwFileVersionLS = 0;
  DWORD dwProductVersionMS = 0;
  DWORD dwProductVersionLS = 0;
  DWORD dwFileFlagsMask = 0;
  DWORD dwFileFlags = 0;
  DWORD dwFileOS = 0;
  DWORD dwFileType = 0;
  DWORD dwFileSubtype = 0;
  DWORD dwFileDateMS = 0;
  DWORD dwFileDateLS = 0;
};
using PVSFixedFileInfo = VSFixedFileInfo *;

UnicodeString StandardTimestamp();
void AddToList(UnicodeString &list, const UnicodeString &value, const UnicodeString &delimiter);

class TStrings {
public:
  wchar_t Delimiter = L',';
  bool StrictDelimiter = false;

  void Add(const UnicodeString &value) { values_.push_back(value); }
  void AddStrings(const TStrings *other) {
    if (other == nullptr) {
      return;
    }
    for (const UnicodeString &value : other->ValuesVector()) {
      Add(value);
    }
  }
  UnicodeString Text() const {
    UnicodeString out;
    for (const UnicodeString &value : values_) {
      out += value;
      out += L"\n";
    }
    return out;
  }
  void Clear() { values_.clear(); names_.clear(); name_values_.clear(); }
  int Count() const { return static_cast<int>(values_.size()); }
  const UnicodeString &operator[](int zeroBasedIndex) const { return values_.at(static_cast<size_t>(zeroBasedIndex)); }
  const std::vector<UnicodeString> &ValuesVector() const { return values_; }

  void SetValue(const UnicodeString &name, const UnicodeString &value) {
    auto found = name_values_.find(name);
    if (found == name_values_.end()) {
      names_.push_back(name);
      values_.push_back(name + L"=" + value);
    } else {
      int index = IndexOfName(name);
      if (index >= 0) {
        values_[static_cast<size_t>(index)] = name + L"=" + value;
      }
    }
    name_values_[name] = value;
  }

  UnicodeString GetValue(const UnicodeString &name) const {
    auto found = name_values_.find(name);
    return found == name_values_.end() ? UnicodeString() : found->second;
  }

  int IndexOfName(const UnicodeString &name) const {
    for (size_t index = 0; index < names_.size(); ++index) {
      if (names_[index] == name) {
        return static_cast<int>(index);
      }
    }
    return -1;
  }

  bool DeleteName(const UnicodeString &name) {
    int index = IndexOfName(name);
    if (index < 0) {
      return false;
    }
    names_.erase(names_.begin() + index);
    values_.erase(values_.begin() + index);
    name_values_.erase(name);
    return true;
  }

  void Delete(int zeroBasedIndex) {
    if (zeroBasedIndex < 0 || zeroBasedIndex >= Count()) {
      throw std::out_of_range("TStrings::Delete index is out of range");
    }
    if (static_cast<size_t>(zeroBasedIndex) < names_.size()) {
      name_values_.erase(names_[static_cast<size_t>(zeroBasedIndex)]);
      names_.erase(names_.begin() + zeroBasedIndex);
    }
    values_.erase(values_.begin() + zeroBasedIndex);
  }

  UnicodeString NameAt(int zeroBasedIndex) const {
    if (zeroBasedIndex < 0 || static_cast<size_t>(zeroBasedIndex) >= names_.size()) {
      const UnicodeString &value = values_.at(static_cast<size_t>(zeroBasedIndex));
      int pos = value.Pos(L'=');
      return pos > 0 ? value.SubString(1, pos - 1) : UnicodeString();
    }
    return names_.at(static_cast<size_t>(zeroBasedIndex));
  }

  UnicodeString ValueFromIndex(int zeroBasedIndex) const {
    UnicodeString name = NameAt(zeroBasedIndex);
    if (!name.IsEmpty()) {
      return GetValue(name);
    }
    const UnicodeString &value = values_.at(static_cast<size_t>(zeroBasedIndex));
    int pos = value.Pos(L'=');
    return pos > 0 ? value.SubString(pos + 1, value.Length()) : UnicodeString();
  }

private:
  std::vector<UnicodeString> values_;
  std::vector<UnicodeString> names_;
  std::map<UnicodeString, UnicodeString> name_values_;
};

class TStringList : public TStrings {};

class TObject {
public:
  virtual ~TObject() = default;
};

class TPersistent : public TObject {};

enum TListNotification { lnAdded, lnDeleted };

class TObjectList : public TObject {
public:
  TObjectList() = default;
  TObjectList(const TObjectList &) = delete;
  TObjectList &operator=(const TObjectList &) = delete;
  ~TObjectList() override { Clear(); }

  int Count() const { return static_cast<int>(items_.size()); }

  TObject *At(int zeroBasedIndex) const { return items_.at(static_cast<size_t>(zeroBasedIndex)); }

  int IndexOf(const TObject *object) const {
    auto it = std::find(items_.begin(), items_.end(), object);
    if (it == items_.end()) {
      return -1;
    }
    return static_cast<int>(std::distance(items_.begin(), it));
  }

  virtual int Add(TObject *object) {
    items_.push_back(object);
    Notify(object, lnAdded);
    return Count() - 1;
  }

  void Insert(int zeroBasedIndex, TObject *object) {
    if (zeroBasedIndex < 0 || zeroBasedIndex > Count()) {
      throw std::out_of_range("TObjectList::Insert index is out of range");
    }
    items_.insert(items_.begin() + zeroBasedIndex, object);
    Notify(object, lnAdded);
  }

  void Delete(int zeroBasedIndex) {
    TObject *object = At(zeroBasedIndex);
    Notify(object, lnDeleted);
    items_.erase(items_.begin() + zeroBasedIndex);
    delete object;
  }

  void Clear() {
    while (!items_.empty()) {
      Delete(Count() - 1);
    }
  }

  template <typename Compare>
  void Sort(Compare compare) {
    std::sort(items_.begin(), items_.end(), [&](TObject *left, TObject *right) {
      return compare(left, right) < 0;
    });
  }

protected:
  virtual void Notify(void *ptr, TListNotification action) {
    (void)ptr;
    (void)action;
  }

  std::vector<TObject *> items_;
};

class TAutoFlag {
public:
  explicit TAutoFlag(bool &flag) : flag_(flag), old_(flag) { flag_ = true; }
  ~TAutoFlag() { flag_ = old_; }

private:
  bool &flag_;
  bool old_;
};

inline void DebugAssert(bool value) {
  if (!value) {
    throw std::logic_error("DebugAssert failed");
  }
}

inline bool DebugAlwaysTrue(bool value) {
  DebugAssert(value);
  return value;
}

inline void DebugFail() {
  throw std::logic_error("DebugFail reached");
}

inline std::string NarrowString(const UnicodeString &value) {
  std::string out;
  out.reserve(value.str().size());
  for (wchar_t ch : value.str()) {
    out.push_back((ch >= 0 && ch <= 0x7F) ? static_cast<char>(ch) : '?');
  }
  return out;
}

class Exception : public std::runtime_error {
public:
  explicit Exception(const UnicodeString &message)
      : std::runtime_error(NarrowString(message)), message_(message) {}
  explicit Exception(const char *message)
      : std::runtime_error(message ? message : ""), message_(message ? message : "") {}
  Exception(const Exception &) = default;
  Exception &operator=(const Exception &) = default;
  ~Exception() override = default;

  virtual UnicodeString Message() const { return message_; }
  virtual UnicodeString ClassName() const { return L"Exception"; }
  virtual UnicodeString QualifiedClassName() const { return ClassName(); }

private:
  UnicodeString message_;
};

} // namespace linscp
