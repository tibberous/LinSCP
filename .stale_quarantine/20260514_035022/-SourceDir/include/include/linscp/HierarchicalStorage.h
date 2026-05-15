#pragma once

#include "linscp/Compat.h"
#include "linscp/IniFile.h"

#include <map>
#include <memory>
#include <vector>

namespace linscp {

enum TStorage { stDetect, stRegistry, stIniFile, stNul };
enum TStorageAccessMode { smRead, smReadWrite };
using TIntMapping = std::map<UnicodeString, int>;

extern TIntMapping AutoSwitchMapping;
extern TIntMapping AutoSwitchReversedMapping;

class THierarchicalStorage : public TObject {
public:
  explicit THierarchicalStorage(UnicodeString storage = L"");
  ~THierarchicalStorage() override = default;

  void ConfigureForSshBackend();
  bool OpenRootKey(bool CanCreate);
  bool OpenSubKey(const UnicodeString &SubKey, bool CanCreate);
  void CloseSubKey();
  void CloseAll();
  bool OpenSubKeyPath(const UnicodeString &KeyPath, bool CanCreate);
  void CloseSubKeyPath();
  void GetSubKeyNames(TStrings *Strings) const;
  void GetValueNames(TStrings *Strings) const;
  bool HasSubKeys() const;
  bool KeyExists(const UnicodeString &SubKey) const;
  bool ValueExists(const UnicodeString &Value) const;
  bool DeleteSubKey(const UnicodeString &Key, bool Recursive = false);
  bool RecursiveDeleteSubKey(const UnicodeString &Key);
  void ClearSubKeys();
  void ReadValues(TStrings *Strings, bool MaintainKeys = false) const;
  void WriteValues(TStrings *Strings, bool MaintainKeys = false);
  void ClearValues();
  bool DeleteValue(const UnicodeString &Name);

  bool ReadBool(const UnicodeString &Name, bool Default) const;
  int ReadInteger(const UnicodeString &Name, int Default) const;
  long long ReadInt64(const UnicodeString &Name, long long Default) const;
  TDateTime ReadDateTime(const UnicodeString &Name, TDateTime Default) const;
  double ReadFloat(const UnicodeString &Name, double Default) const;
  UnicodeString ReadStringRaw(const UnicodeString &Name, const UnicodeString &Default) const;
  UnicodeString ReadString(const UnicodeString &Name, const UnicodeString &Default) const;
  size_t ReadBinaryData(const UnicodeString &Name, void *Buffer, size_t Size) const;
  RawByteString ReadBinaryData(const UnicodeString &Name) const;
  RawByteString ReadStringAsBinaryData(const UnicodeString &Name, const RawByteString &Default) const;

  template <typename T>
  T ReadEnum(const UnicodeString &Name, const T &Default, const TIntMapping &Mapping = TIntMapping()) const {
    int value = ReadInteger(Name, static_cast<int>(Default));
    if (!Mapping.empty()) {
      auto found = Mapping.find(Name);
      if (found != Mapping.end()) {
        value = found->second;
      }
    }
    return static_cast<T>(value);
  }

  void WriteBool(const UnicodeString &Name, bool Value);
  void WriteStringRaw(const UnicodeString &Name, const UnicodeString &Value);
  void WriteInteger(const UnicodeString &Name, int Value);
  void WriteInt64(const UnicodeString &Name, long long Value);
  void WriteDateTime(const UnicodeString &Name, TDateTime Value);
  void WriteFloat(const UnicodeString &Name, double Value);
  void WriteBinaryData(const UnicodeString &Name, const void *Buffer, int Size);
  void WriteString(const UnicodeString &Name, const UnicodeString &Value);
  void WriteBinaryData(const UnicodeString &Name, const RawByteString &Value);
  void WriteBinaryDataAsString(const UnicodeString &Name, const RawByteString &Value);

  void Flush();

  const UnicodeString &Storage() const { return FStorage; }
  UnicodeString CurrentSubKey() const;
  TStorageAccessMode AccessMode() const { return FAccessMode; }
  void SetAccessMode(TStorageAccessMode value) { FAccessMode = value; }
  bool Explicit() const { return FExplicit; }
  void SetExplicit(bool value) { FExplicit = value; }
  bool ForceSave() const { return FForceSave; }
  void SetForceSave(bool value) { FForceSave = value; }
  bool MungeStringValues() const { return FMungeStringValues; }
  void SetMungeStringValues(bool value) { FMungeStringValues = value; }
  UnicodeString Source() const { return FStorage; }
  bool Temporary() const { return FStorage == L"nul" || FStorage.IsEmpty(); }
  const UnicodeString &UnmungedRoot() const { return FUnmungedRoot; }
  void SetUnmungedRoot(const UnicodeString &value) { FUnmungedRoot = value; }

private:
  using ValueMap = std::map<UnicodeString, UnicodeString>;
  using KeyMap = std::map<UnicodeString, ValueMap>;

  UnicodeString FStorage;
  std::vector<UnicodeString> FKeyStack;
  TStorageAccessMode FAccessMode = smReadWrite;
  bool FExplicit = false;
  bool FForceSave = false;
  bool FMungeStringValues = false;
  UnicodeString FUnmungedRoot;
  KeyMap FKeys;
  std::unique_ptr<TIniFile> FIniFile;
  bool FDirty = false;

  bool UsesIniBacking() const;
  std::vector<std::filesystem::path> IniSearchPaths() const;
  void LoadIniBacking();
  void MarkDirty();
  UnicodeString JoinPath(const UnicodeString &left, const UnicodeString &right) const;
  const ValueMap *CurrentValues() const;
  ValueMap &MutableCurrentValues();
};

class TRegistryStorage : public THierarchicalStorage {
public:
  explicit TRegistryStorage(const UnicodeString &storage = L"") : THierarchicalStorage(storage) {}
  bool Copy(TRegistryStorage *storage);
};

class TIniFileStorage : public THierarchicalStorage {
public:
  explicit TIniFileStorage(const UnicodeString &storage = L"") : THierarchicalStorage(storage) {}
  static TIniFileStorage *CreateFromPath(const UnicodeString &storage) { return new TIniFileStorage(storage); }
  static TIniFileStorage *CreateNul() { return new TIniFileStorage(L"nul"); }
};

class TOptionsStorage : public THierarchicalStorage {
public:
  TOptionsStorage(TStrings *options, bool allowWrite);
};

UnicodeString SshBackendMungeStr(const UnicodeString &str);
ByteString SshBackendStr(const UnicodeString &str);
TIntMapping CreateIntMappingFromEnumNames(const UnicodeString &names);

} // namespace linscp
