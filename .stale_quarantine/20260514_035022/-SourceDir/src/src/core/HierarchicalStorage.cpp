// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/HierarchicalStorage.h"

#include <cstring>
#include <filesystem>

namespace linscp {

TIntMapping AutoSwitchMapping;
TIntMapping AutoSwitchReversedMapping;

THierarchicalStorage::THierarchicalStorage(UnicodeString storage) : FStorage(std::move(storage)) {
  FKeys[L""] = ValueMap{};
  if (UsesIniBacking()) {
    FIniFile = std::make_unique<TIniFile>(IniSearchPaths());
    LoadIniBacking();
  }
}

bool THierarchicalStorage::UsesIniBacking() const {
  if (FStorage == L"nul" || FStorage == L"options-rw" || FStorage == L"options-ro") {
    return false;
  }
  return true;
}

std::vector<std::filesystem::path> THierarchicalStorage::IniSearchPaths() const {
  if (FStorage.IsEmpty() || FStorage == L"registry" || FStorage.Pos(L"Software/") == 1 || FStorage.Pos(L"Software\\") == 1) {
    return TIniFile::DefaultSearchPaths();
  }
  return {std::filesystem::path(ByteString(FStorage).str())};
}

void THierarchicalStorage::LoadIniBacking() {
  if (!FIniFile) {
    return;
  }
  FKeys.clear();
  FKeys[L""] = ValueMap{};
  FIniFile->Load();
  for (const auto &section : FIniFile->Data()) {
    FKeys[section.first] = section.second;
  }
  FDirty = false;
}

void THierarchicalStorage::MarkDirty() {
  if (FIniFile) {
    FDirty = true;
  }
}

void THierarchicalStorage::ConfigureForSshBackend() {}

bool THierarchicalStorage::OpenRootKey(bool CanCreate) {
  DebugUsedParam(CanCreate);
  FKeyStack.clear();
  FKeys[L""];
  return true;
}

UnicodeString THierarchicalStorage::JoinPath(const UnicodeString &left, const UnicodeString &right) const {
  if (left.IsEmpty()) {
    return right;
  }
  if (right.IsEmpty()) {
    return left;
  }
  return left + L"/" + right;
}

UnicodeString THierarchicalStorage::CurrentSubKey() const {
  UnicodeString path;
  for (const auto &part : FKeyStack) {
    path = JoinPath(path, part);
  }
  return path;
}

bool THierarchicalStorage::OpenSubKey(const UnicodeString &SubKey, bool CanCreate) {
  const UnicodeString path = JoinPath(CurrentSubKey(), SubKey);
  const bool existed = FKeys.find(path) != FKeys.end();
  if (!CanCreate && !existed) {
    bool hasDescendant = false;
    const UnicodeString prefix = path + L"/";
    for (const auto &entry : FKeys) {
      if (entry.first.Pos(prefix) == 1) {
        hasDescendant = true;
        break;
      }
    }
    if (!hasDescendant) {
      return false;
    }
  }
  FKeys[path];
  if (!existed && CanCreate) {
    MarkDirty();
  }
  FKeyStack.push_back(SubKey);
  return true;
}

void THierarchicalStorage::CloseSubKey() {
  if (!FKeyStack.empty()) {
    FKeyStack.pop_back();
  }
}

void THierarchicalStorage::CloseAll() { FKeyStack.clear(); }

bool THierarchicalStorage::OpenSubKeyPath(const UnicodeString &KeyPath, bool CanCreate) {
  UnicodeString rest = KeyPath;
  while (!rest.IsEmpty()) {
    UnicodeString part = CutToChar(rest, L'/', false);
    if (part.IsEmpty()) {
      continue;
    }
    if (!OpenSubKey(part, CanCreate)) {
      return false;
    }
  }
  return true;
}

void THierarchicalStorage::CloseSubKeyPath() { CloseAll(); }

const THierarchicalStorage::ValueMap *THierarchicalStorage::CurrentValues() const {
  auto found = FKeys.find(CurrentSubKey());
  return found == FKeys.end() ? nullptr : &found->second;
}

THierarchicalStorage::ValueMap &THierarchicalStorage::MutableCurrentValues() {
  return FKeys[CurrentSubKey()];
}

void THierarchicalStorage::GetSubKeyNames(TStrings *Strings) const {
  if (Strings == nullptr) {
    return;
  }
  const UnicodeString prefix = CurrentSubKey().IsEmpty() ? UnicodeString() : CurrentSubKey() + L"/";
  std::vector<UnicodeString> names;
  for (const auto &entry : FKeys) {
    const UnicodeString &key = entry.first;
    if (key == CurrentSubKey() || (!prefix.IsEmpty() && key.Pos(prefix) != 1)) {
      continue;
    }
    UnicodeString tail = prefix.IsEmpty() ? key : key.SubString(prefix.Length() + 1, key.Length());
    UnicodeString name = CutToChar(tail, L'/', false);
    if (!name.IsEmpty() && std::find(names.begin(), names.end(), name) == names.end()) {
      names.push_back(name);
      Strings->Add(name);
    }
  }
}

void THierarchicalStorage::GetValueNames(TStrings *Strings) const {
  if (Strings == nullptr) {
    return;
  }
  if (const ValueMap *values = CurrentValues()) {
    for (const auto &entry : *values) {
      Strings->Add(entry.first);
    }
  }
}

bool THierarchicalStorage::HasSubKeys() const {
  TStrings names;
  GetSubKeyNames(&names);
  return names.Count() > 0;
}

bool THierarchicalStorage::KeyExists(const UnicodeString &SubKey) const {
  return FKeys.find(JoinPath(CurrentSubKey(), SubKey)) != FKeys.end();
}

bool THierarchicalStorage::ValueExists(const UnicodeString &Value) const {
  const ValueMap *values = CurrentValues();
  return values != nullptr && values->find(Value) != values->end();
}

bool THierarchicalStorage::DeleteSubKey(const UnicodeString &Key, bool Recursive) {
  const UnicodeString path = JoinPath(CurrentSubKey(), Key);
  if (!Recursive && FKeys.find(path) == FKeys.end()) {
    return false;
  }
  std::vector<UnicodeString> doomed;
  for (const auto &entry : FKeys) {
    if (entry.first == path || (Recursive && entry.first.Pos(path + L"/") == 1)) {
      doomed.push_back(entry.first);
    }
  }
  for (const auto &key : doomed) {
    FKeys.erase(key);
  }
  if (!doomed.empty()) {
    MarkDirty();
  }
  return !doomed.empty();
}

bool THierarchicalStorage::RecursiveDeleteSubKey(const UnicodeString &Key) { return DeleteSubKey(Key, true); }
void THierarchicalStorage::ClearSubKeys() {
  TStrings names;
  GetSubKeyNames(&names);
  for (int index = 0; index < names.Count(); ++index) {
    DeleteSubKey(names[index], true);
  }
}

void THierarchicalStorage::ReadValues(TStrings *Strings, bool MaintainKeys) const {
  DebugUsedParam(MaintainKeys);
  if (Strings == nullptr) {
    return;
  }
  if (const ValueMap *values = CurrentValues()) {
    for (const auto &entry : *values) {
      Strings->SetValue(entry.first, entry.second);
    }
  }
}

void THierarchicalStorage::WriteValues(TStrings *Strings, bool MaintainKeys) {
  if (!MaintainKeys) {
    ClearValues();
  }
  if (Strings == nullptr) {
    return;
  }
  for (int index = 0; index < Strings->Count(); ++index) {
    const UnicodeString name = Strings->NameAt(index);
    if (!name.IsEmpty()) {
      WriteString(name, Strings->ValueFromIndex(index));
    }
  }
}

void THierarchicalStorage::ClearValues() {
  MutableCurrentValues().clear();
  MarkDirty();
}
bool THierarchicalStorage::DeleteValue(const UnicodeString &Name) {
  const bool deleted = MutableCurrentValues().erase(Name) > 0;
  if (deleted) {
    MarkDirty();
  }
  return deleted;
}

UnicodeString THierarchicalStorage::ReadStringRaw(const UnicodeString &Name, const UnicodeString &Default) const {
  const ValueMap *values = CurrentValues();
  if (values == nullptr) {
    return Default;
  }
  auto found = values->find(Name);
  return found == values->end() ? Default : found->second;
}

UnicodeString THierarchicalStorage::ReadString(const UnicodeString &Name, const UnicodeString &Default) const { return ReadStringRaw(Name, Default); }
bool THierarchicalStorage::ReadBool(const UnicodeString &Name, bool Default) const {
  const UnicodeString text = ReadString(Name, Default ? L"1" : L"0").Trim().LowerCase();
  if (text == L"1" || text == L"true" || text == L"yes" || text == L"on") {
    return true;
  }
  if (text == L"0" || text == L"false" || text == L"no" || text == L"off") {
    return false;
  }
  return StrToIntDef(text, Default ? 1 : 0) != 0;
}
int THierarchicalStorage::ReadInteger(const UnicodeString &Name, int Default) const { return StrToIntDef(ReadString(Name, IntToStr(Default)), Default); }
long long THierarchicalStorage::ReadInt64(const UnicodeString &Name, long long Default) const { return static_cast<long long>(ReadInteger(Name, static_cast<int>(Default))); }
TDateTime THierarchicalStorage::ReadDateTime(const UnicodeString &Name, TDateTime Default) const { return static_cast<TDateTime>(ReadFloat(Name, Default)); }
double THierarchicalStorage::ReadFloat(const UnicodeString &Name, double Default) const {
  try {
    size_t parsed = 0;
    double value = std::stod(ReadString(Name, UnicodeString()).str(), &parsed);
    return parsed == ReadString(Name, UnicodeString()).str().size() ? value : Default;
  } catch (...) {
    return Default;
  }
}

size_t THierarchicalStorage::ReadBinaryData(const UnicodeString &Name, void *Buffer, size_t Size) const {
  RawByteString data = ReadBinaryData(Name);
  const size_t copySize = std::min(Size, static_cast<size_t>(data.Length()));
  if (Buffer != nullptr && copySize > 0) {
    std::memcpy(Buffer, data.c_str(), copySize);
  }
  return copySize;
}

RawByteString THierarchicalStorage::ReadBinaryData(const UnicodeString &Name) const { return HexToBytes(ReadString(Name, L"")); }
RawByteString THierarchicalStorage::ReadStringAsBinaryData(const UnicodeString &Name, const RawByteString &Default) const {
  UnicodeString value = ReadString(Name, UnicodeString());
  return value.IsEmpty() ? Default : RawByteString(value);
}

void THierarchicalStorage::WriteStringRaw(const UnicodeString &Name, const UnicodeString &Value) {
  MutableCurrentValues()[Name] = Value;
  MarkDirty();
}
void THierarchicalStorage::WriteString(const UnicodeString &Name, const UnicodeString &Value) { WriteStringRaw(Name, Value); }
void THierarchicalStorage::WriteBool(const UnicodeString &Name, bool Value) { WriteInteger(Name, Value ? 1 : 0); }
void THierarchicalStorage::WriteInteger(const UnicodeString &Name, int Value) { WriteString(Name, IntToStr(Value)); }
void THierarchicalStorage::WriteInt64(const UnicodeString &Name, long long Value) { WriteString(Name, UnicodeString(std::to_wstring(Value))); }
void THierarchicalStorage::WriteDateTime(const UnicodeString &Name, TDateTime Value) { WriteFloat(Name, Value); }
void THierarchicalStorage::WriteFloat(const UnicodeString &Name, double Value) { WriteString(Name, UnicodeString(std::to_wstring(Value))); }
void THierarchicalStorage::WriteBinaryData(const UnicodeString &Name, const void *Buffer, int Size) {
  WriteString(Name, BytesToHex(static_cast<const unsigned char *>(Buffer), Size));
}
void THierarchicalStorage::WriteBinaryData(const UnicodeString &Name, const RawByteString &Value) {
  WriteBinaryData(Name, Value.c_str(), Value.Length());
}
void THierarchicalStorage::WriteBinaryDataAsString(const UnicodeString &Name, const RawByteString &Value) { WriteString(Name, UTF8ToString(Value)); }
void THierarchicalStorage::Flush() {
  if (!FIniFile || !FDirty) {
    return;
  }
  FIniFile->Clear();
  for (const auto &key : FKeys) {
    for (const auto &value : key.second) {
      FIniFile->WriteString(key.first, value.first, value.second);
    }
  }
  FIniFile->Save();
  FDirty = false;
}

bool TRegistryStorage::Copy(TRegistryStorage *storage) {
  if (storage == nullptr) {
    return false;
  }
  CloseAll();
  storage->CloseAll();
  TStrings subKeys;
  storage->GetSubKeyNames(&subKeys);
  for (int index = 0; index < subKeys.Count(); ++index) {
    if (storage->OpenSubKey(subKeys[index], false)) {
      OpenSubKey(subKeys[index], true);
      TStrings values;
      storage->ReadValues(&values, false);
      WriteValues(&values, false);
      CloseSubKey();
      storage->CloseSubKey();
    }
  }
  Flush();
  return true;
}

TOptionsStorage::TOptionsStorage(TStrings *options, bool allowWrite) : THierarchicalStorage(allowWrite ? L"options-rw" : L"options-ro") {
  if (options != nullptr) {
    WriteValues(options, false);
  }
}

UnicodeString SshBackendMungeStr(const UnicodeString &str) { return str; }
ByteString SshBackendStr(const UnicodeString &str) { return ByteString(str); }

TIntMapping CreateIntMappingFromEnumNames(const UnicodeString &names) {
  TIntMapping mapping;
  UnicodeString rest = names;
  int value = 0;
  while (!rest.IsEmpty()) {
    UnicodeString name = CutToChar(rest, L',', true).Trim();
    if (!name.IsEmpty()) {
      mapping[name] = value++;
    }
  }
  return mapping;
}

} // namespace linscp
