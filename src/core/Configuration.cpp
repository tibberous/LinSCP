// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/Configuration.h"
#include "linscp/Security.h"
#include "linscp/Usage.h"

#include <array>
#include <filesystem>

namespace linscp {

const wchar_t *AutoSwitchNames = L"On;Off;Auto";
const wchar_t *NotAutoSwitchNames = L"Off;On;Auto";

const UnicodeString OriginalLegacySshStorageKey(L"legacy-ssh-storage");
const UnicodeString KittyRegistryStorageKey(L"Software/9bis/Kitty");
const UnicodeString OriginalSshClientExecutable(L"ssh");
const UnicodeString KittyExecutable(L"kitty");

const UnicodeString Sha1ChecksumAlg(L"sha-1");
const UnicodeString Sha224ChecksumAlg(L"sha-224");
const UnicodeString Sha256ChecksumAlg(L"sha-256");
const UnicodeString Sha384ChecksumAlg(L"sha-384");
const UnicodeString Sha512ChecksumAlg(L"sha-512");
const UnicodeString Md5ChecksumAlg(L"md5");
const UnicodeString Crc32ChecksumAlg(L"crc32");
const UnicodeString SshFingerprintType(L"ssh");
const UnicodeString TlsFingerprintType(L"tls");
const UnicodeString FtpsCertificateStorageKey(L"FtpsCertificates");
const UnicodeString HttpsCertificateStorageKey(L"HttpsCertificates");
const int BelowNormalLogLevels = 1;
const UnicodeString OpensshFolderName(L".ssh");
const UnicodeString OpensshAuthorizedKeysFileName(L"authorized_keys");

namespace {
constexpr char Base64Alphabet[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

UnicodeString EncodeBase64(const RawByteString &input) {
  std::string out;
  const std::string &src = input.str();
  for (size_t i = 0; i < src.size(); i += 3) {
    const unsigned int b0 = static_cast<unsigned char>(src[i]);
    const unsigned int b1 = (i + 1 < src.size()) ? static_cast<unsigned char>(src[i + 1]) : 0;
    const unsigned int b2 = (i + 2 < src.size()) ? static_cast<unsigned char>(src[i + 2]) : 0;
    out.push_back(Base64Alphabet[(b0 >> 2) & 0x3F]);
    out.push_back(Base64Alphabet[((b0 << 4) | (b1 >> 4)) & 0x3F]);
    out.push_back(i + 1 < src.size() ? Base64Alphabet[((b1 << 2) | (b2 >> 6)) & 0x3F] : '=');
    out.push_back(i + 2 < src.size() ? Base64Alphabet[b2 & 0x3F] : '=');
  }
  return UnicodeString(out.c_str());
}

int DecodeBase64Char(char ch) {
  if (ch >= 'A' && ch <= 'Z') return ch - 'A';
  if (ch >= 'a' && ch <= 'z') return ch - 'a' + 26;
  if (ch >= '0' && ch <= '9') return ch - '0' + 52;
  if (ch == '+') return 62;
  if (ch == '/') return 63;
  return -1;
}

RawByteString DecodeBase64(const UnicodeString &input) {
  std::string out;
  std::array<int, 4> block{};
  int count = 0;
  for (wchar_t wch : input.str()) {
    const char ch = static_cast<char>(wch);
    if (std::iswspace(wch)) {
      continue;
    }
    block[static_cast<size_t>(count++)] = (ch == '=') ? -2 : DecodeBase64Char(ch);
    if (count != 4) {
      continue;
    }
    if (block[0] < 0 || block[1] < 0) {
      return RawByteString();
    }
    out.push_back(static_cast<char>((block[0] << 2) | ((block[1] & 0x30) >> 4)));
    if (block[2] != -2) {
      if (block[2] < 0) return RawByteString();
      out.push_back(static_cast<char>(((block[1] & 0x0F) << 4) | ((block[2] & 0x3C) >> 2)));
    }
    if (block[3] != -2) {
      if (block[3] < 0 || block[2] < 0) return RawByteString();
      out.push_back(static_cast<char>(((block[2] & 0x03) << 6) | block[3]));
    }
    count = 0;
  }
  return RawByteString(std::move(out));
}

UnicodeString DefaultConfigPath() { return L"config.ini"; }
} // namespace

TSshHostCA::TSshHostCA()
    : PermitRsaSha1(false), PermitRsaSha256(true), PermitRsaSha512(true) {}

bool TSshHostCA::Load(THierarchicalStorage *Storage) {
  if (Storage == nullptr) {
    return false;
  }
  PublicKey = DecodeBase64(Storage->ReadString(L"PublicKey", EncodeBase64(PublicKey)));
  ValidityExpression = Storage->ReadString(L"Validity", ValidityExpression);
  PermitRsaSha1 = Storage->ReadBool(L"PermitRSASHA1", PermitRsaSha1);
  PermitRsaSha256 = Storage->ReadBool(L"PermitRSASHA256", PermitRsaSha256);
  PermitRsaSha512 = Storage->ReadBool(L"PermitRSASHA512", PermitRsaSha512);
  return !PublicKey.IsEmpty() && !ValidityExpression.IsEmpty();
}

void TSshHostCA::Save(THierarchicalStorage *Storage) const {
  if (Storage == nullptr) {
    return;
  }
  Storage->WriteString(L"PublicKey", EncodeBase64(PublicKey));
  Storage->WriteString(L"Validity", ValidityExpression);
  Storage->WriteBool(L"PermitRSASHA1", PermitRsaSha1);
  Storage->WriteBool(L"PermitRSASHA256", PermitRsaSha256);
  Storage->WriteBool(L"PermitRSASHA512", PermitRsaSha512);
}

TSshHostCAList::TSshHostCAList() = default;
TSshHostCAList::TSshHostCAList(const TSshHostCA::TList &List) : FList(List) {}
TSshHostCAList &TSshHostCAList::operator=(const TSshHostCAList &other) {
  FList = other.FList;
  return *this;
}
void TSshHostCAList::Default() { FList.clear(); }
const TSshHostCA::TList &TSshHostCAList::GetList() const { return FList; }
int TSshHostCAList::GetCount() const { return static_cast<int>(FList.size()); }
const TSshHostCA *TSshHostCAList::Get(int Index) const { return &FList.at(static_cast<size_t>(Index)); }
const TSshHostCA *TSshHostCAList::Find(const UnicodeString &Name) const {
  for (const auto &entry : FList) {
    if (SameStr(entry.Name, Name)) {
      return &entry;
    }
  }
  return nullptr;
}

void TSshHostCAList::Save(THierarchicalStorage *Storage) {
  if (Storage == nullptr) {
    return;
  }
  Storage->ClearSubKeys();
  for (const auto &entry : FList) {
    if (Storage->OpenSubKey(entry.Name, true)) {
      entry.Save(Storage);
      Storage->CloseSubKey();
    }
  }
}

void TSshHostCAList::Load(THierarchicalStorage *Storage) {
  FList.clear();
  if (Storage == nullptr) {
    return;
  }
  TStringList subKeys;
  Storage->GetSubKeyNames(&subKeys);
  for (int index = 0; index < subKeys.Count(); ++index) {
    TSshHostCA hostCA;
    hostCA.Name = subKeys[index];
    if (Storage->OpenSubKey(hostCA.Name, false)) {
      if (hostCA.Load(Storage)) {
        FList.push_back(hostCA);
      }
      Storage->CloseSubKey();
    }
  }
}

TConfiguration::TConfiguration()
    : FUsage(std::make_unique<TUsage>(this)), FSshHostCAList(std::make_unique<TSshHostCAList>()),
      FLegacyBackendSshHostCAList(std::make_unique<TSshHostCAList>()) {
  CompoundVersion = 6080000;
  Default();
}

TConfiguration::~TConfiguration() = default;

void TConfiguration::Default() {
  FStorage = stIniFile;
  FDontSave = false;
  FChanged = false;
  FUpdating = 0;
  CollectUsage = true;
  ForceSave = false;
  Scripting = false;
  RandomSeedFile = L"./linscp.rnd";
  LegacySshStorageKey = OriginalLegacySshStorageKey;
  StoredSessionsSubKey = L"Sessions";
  CertificateStorage = L"";
  AWSAPI = L"";
  ChecksumCommands = Sha256ChecksumAlg + L";" + Sha1ChecksumAlg + L";" + Md5ChecksumAlg;
  LocalPortNumberMin = 0;
  LocalPortNumberMax = 0;
  QueueTransfersLimit = 2;
  SshHostCAsFromLegacyBackend = false;
  HttpsCertificateValidation = 1;
  SynchronizationChecksumAlgs = Sha256ChecksumAlg + L";" + Md5ChecksumAlg;
  FSshHostCAList->Default();
}

void TConfiguration::Changed() {
  if (FUpdating == 0) {
    FChanged = true;
  }
}

void TConfiguration::UpdateStaticUsage() {
  if (FUsage) {
    FUsage->UpdateCurrentVersion();
  }
}

void TConfiguration::Load(THierarchicalStorage *Storage) { LoadData(Storage); }

void TConfiguration::Save() {
  if (FDontSave && !ForceSave) {
    return;
  }
  std::unique_ptr<THierarchicalStorage> storage(CreateConfigStorage());
  SaveData(storage.get(), true);
  storage->Flush();
  FChanged = false;
}

void TConfiguration::SaveExplicit() {
  ForceSave = true;
  Save();
  ForceSave = false;
}

void TConfiguration::SaveData(THierarchicalStorage *Storage, bool All) {
  DebugUsedParam(All);
  if (Storage == nullptr) {
    return;
  }
  Storage->OpenRootKey(true);
  Storage->WriteInteger(L"CompoundVersion", CompoundVersion);
  Storage->WriteBool(L"CollectUsage", CollectUsage);
  Storage->WriteString(L"RandomSeedFile", RandomSeedFile);
  Storage->WriteString(L"LegacySshStorageKey", LegacySshStorageKey);
  Storage->WriteInteger(L"QueueTransfersLimit", QueueTransfersLimit);
  Storage->WriteInteger(L"HttpsCertificateValidation", HttpsCertificateValidation);
  Storage->WriteString(L"SynchronizationChecksumAlgs", SynchronizationChecksumAlgs);
  if (Storage->OpenSubKey(L"SshHostCAs", true)) {
    FSshHostCAList->Save(Storage);
    Storage->CloseSubKey();
  }
  if (Storage->OpenSubKey(L"Usage", true)) {
    FUsage->Save(Storage);
    Storage->CloseSubKey();
  }
}

void TConfiguration::LoadData(THierarchicalStorage *Storage) {
  if (Storage == nullptr) {
    return;
  }
  Storage->OpenRootKey(false);
  CompoundVersion = Storage->ReadInteger(L"CompoundVersion", CompoundVersion);
  CollectUsage = Storage->ReadBool(L"CollectUsage", CollectUsage);
  RandomSeedFile = Storage->ReadString(L"RandomSeedFile", RandomSeedFile);
  LegacySshStorageKey = Storage->ReadString(L"LegacySshStorageKey", LegacySshStorageKey);
  QueueTransfersLimit = Storage->ReadInteger(L"QueueTransfersLimit", QueueTransfersLimit);
  HttpsCertificateValidation = Storage->ReadInteger(L"HttpsCertificateValidation", HttpsCertificateValidation);
  SynchronizationChecksumAlgs = Storage->ReadString(L"SynchronizationChecksumAlgs", SynchronizationChecksumAlgs);
  if (Storage->OpenSubKey(L"SshHostCAs", false)) {
    FSshHostCAList->Load(Storage);
    Storage->CloseSubKey();
  }
  if (Storage->OpenSubKey(L"Usage", false)) {
    FUsage->Load(Storage);
    Storage->CloseSubKey();
  }
}

void TConfiguration::MoveStorage(TStorage AStorage, const UnicodeString &ACustomIniFileStorageName) {
  FStorage = AStorage;
  FCustomIniFileStorageName = ACustomIniFileStorageName;
  Changed();
}
void TConfiguration::ScheduleCustomIniFileStorageUse(const UnicodeString &ACustomIniFileStorageName) {
  FCustomIniFileStorageName = ACustomIniFileStorageName;
  Changed();
}
void TConfiguration::SetExplicitIniFileStorageName(const UnicodeString &FileName) {
  FIniFileStorageName = FileName;
  FStorage = FileName.IsEmpty() ? stIniFile : stIniFile;
  Changed();
}
void TConfiguration::SetNulStorage() {
  FStorage = stNul;
  FIniFileStorageName = L"nul";
  Changed();
}

UnicodeString TConfiguration::GetAutomaticIniFileStorageName(bool ReadingOnly) const {
  DebugUsedParam(ReadingOnly);
  return DefaultConfigPath();
}
UnicodeString TConfiguration::GetDefaultIniFileExportPath() const { return DefaultConfigPath(); }
UnicodeString TConfiguration::GetIniFileParamValue() const { return IniFileStorageName(); }

void TConfiguration::Export(const UnicodeString &FileName) {
  std::unique_ptr<THierarchicalStorage> storage(TIniFileStorage::CreateFromPath(FileName));
  SaveData(storage.get(), true);
  storage->Flush();
}
void TConfiguration::Import(const UnicodeString &FileName) {
  std::unique_ptr<THierarchicalStorage> storage(TIniFileStorage::CreateFromPath(FileName));
  LoadData(storage.get());
}
void TConfiguration::CleanupConfiguration() {
  std::unique_ptr<THierarchicalStorage> storage(CreateConfigStorage());
  storage->ClearValues();
  storage->ClearSubKeys();
  storage->Flush();
}
void TConfiguration::CleanupIniFile() { CleanupConfiguration(); }
void TConfiguration::CleanupCaches() {}
bool TConfiguration::HasAnyCache() const { return false; }
void TConfiguration::CleanupRandomSeedFile() {}
void TConfiguration::BeginUpdate() { ++FUpdating; }
void TConfiguration::EndUpdate() {
  if (FUpdating > 0) {
    --FUpdating;
  }
}
void TConfiguration::DontSave() { FDontSave = true; }

THierarchicalStorage *TConfiguration::CreateConfigStorage() {
  if (FStorage == stNul || FIniFileStorageName == L"nul") {
    return TIniFileStorage::CreateNul();
  }
  return TIniFileStorage::CreateFromPath(GetIniFileStorageName(false));
}
THierarchicalStorage *TConfiguration::CreateConfigRegistryStorage() { return new TRegistryStorage(RegistryStorageKey()); }
THierarchicalStorage *TConfiguration::CreateScpStorage(bool &SessionList) {
  SessionList = true;
  return CreateConfigStorage();
}

RawByteString TConfiguration::EncryptPassword(UnicodeString Password, UnicodeString Key) {
  return ::linscp::EncryptPassword(Password, Key, PWALG_SIMPLE);
}
UnicodeString TConfiguration::DecryptPassword(RawByteString Password, UnicodeString Key) {
  return ::linscp::DecryptPassword(Password, Key, PWALG_SIMPLE);
}
RawByteString TConfiguration::StronglyRecryptPassword(RawByteString Password, UnicodeString Key) {
  return ::linscp::EncryptPassword(::linscp::DecryptPassword(Password, Key, PWALG_SIMPLE), Key, PWALG_SIMPLE);
}

bool TConfiguration::RegistryPathExists(const UnicodeString &RegistryPath) {
  std::unique_ptr<THierarchicalStorage> storage(new TRegistryStorage(RegistryPath));
  return storage->OpenRootKey(false) && (storage->HasSubKeys() || !RegistryPath.IsEmpty());
}
bool TConfiguration::HasLocalPortNumberLimits() const { return LocalPortNumberMin > 0 && LocalPortNumberMax >= LocalPortNumberMin; }
UnicodeString TConfiguration::TemporaryDir(bool Mask) {
  return Mask ? UnicodeString(L"/tmp/linscp-XXXXXX") : UnicodeString(L"/tmp");
}
UnicodeString TConfiguration::GetVersionStrHuman() const { return L"LinSCP port configuration"; }

UnicodeString TConfiguration::RegistryStorageKey() const { return L"Software/LinSCP/LinSCP"; }
UnicodeString TConfiguration::GetIniFileStorageName(bool ReadingOnly) const {
  DebugUsedParam(ReadingOnly);
  if (!FIniFileStorageName.IsEmpty()) {
    return FIniFileStorageName;
  }
  if (!FCustomIniFileStorageName.IsEmpty()) {
    return FCustomIniFileStorageName;
  }
  if (!FVirtualIniFileStorageName.IsEmpty()) {
    return FVirtualIniFileStorageName;
  }
  return GetAutomaticIniFileStorageName(ReadingOnly);
}
UnicodeString TConfiguration::IniFileStorageName() const { return GetIniFileStorageName(false); }
UnicodeString TConfiguration::IniFileStorageNameForReading() const { return GetIniFileStorageName(true); }
bool TConfiguration::Persistent() const { return FStorage != stNul; }
const TSshHostCAList *TConfiguration::ActiveSshHostCAList() const {
  return SshHostCAsFromLegacyBackend ? FLegacyBackendSshHostCAList.get() : FSshHostCAList.get();
}
void TConfiguration::SetSshHostCAList(const TSshHostCAList *value) {
  if (value != nullptr) {
    *FSshHostCAList = *value;
    Changed();
  }
}

void TShortCuts::Add(int ShortCut) { FShortCuts.insert(ShortCut); }
bool TShortCuts::Has(int ShortCut) const { return FShortCuts.find(ShortCut) != FShortCuts.end(); }

} // namespace linscp
