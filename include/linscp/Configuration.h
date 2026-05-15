#pragma once

#include "linscp/Compat.h"
#include "linscp/HierarchicalStorage.h"

#include <memory>
#include <set>
#include <vector>

namespace linscp {

extern const wchar_t *AutoSwitchNames;
extern const wchar_t *NotAutoSwitchNames;
enum TAutoSwitch { asOn, asOff, asAuto };

class TUsage;
class TStoredSessionList;
class TCopyParamType;
class TRemoteDirectoryChangesCache;

class TSshHostCA {
public:
  TSshHostCA();
  void Save(THierarchicalStorage *Storage) const;
  bool Load(THierarchicalStorage *Storage);

  UnicodeString Name;
  RawByteString PublicKey;
  UnicodeString ValidityExpression;
  bool PermitRsaSha1;
  bool PermitRsaSha256;
  bool PermitRsaSha512;

  using TList = std::vector<TSshHostCA>;
};

class TSshHostCAList {
public:
  TSshHostCAList();
  explicit TSshHostCAList(const TSshHostCA::TList &List);
  TSshHostCAList &operator=(const TSshHostCAList &other);

  void Default();
  const TSshHostCA::TList &GetList() const;
  int GetCount() const;
  const TSshHostCA *Get(int Index) const;
  const TSshHostCA *Find(const UnicodeString &Name) const;

  void Save(THierarchicalStorage *Storage);
  void Load(THierarchicalStorage *Storage);

private:
  TSshHostCA::TList FList;
};

class TConfiguration : public TObject {
public:
  TConfiguration();
  ~TConfiguration() override;

  void Default();
  void UpdateStaticUsage();
  void Load(THierarchicalStorage *Storage);
  void Save();
  void SaveExplicit();
  void MoveStorage(TStorage AStorage, const UnicodeString &ACustomIniFileStorageName);
  void ScheduleCustomIniFileStorageUse(const UnicodeString &ACustomIniFileStorageName);
  void SetExplicitIniFileStorageName(const UnicodeString &FileName);
  void SetNulStorage();
  UnicodeString GetAutomaticIniFileStorageName(bool ReadingOnly) const;
  UnicodeString GetDefaultIniFileExportPath() const;
  UnicodeString GetIniFileParamValue() const;
  void Export(const UnicodeString &FileName);
  void Import(const UnicodeString &FileName);
  void CleanupConfiguration();
  void CleanupIniFile();
  void CleanupCaches();
  bool HasAnyCache() const;
  void CleanupRandomSeedFile();
  void BeginUpdate();
  void EndUpdate();
  void DontSave();

  THierarchicalStorage *CreateConfigStorage();
  THierarchicalStorage *CreateConfigRegistryStorage();
  virtual THierarchicalStorage *CreateScpStorage(bool &SessionList);

  virtual RawByteString EncryptPassword(UnicodeString Password, UnicodeString Key);
  virtual UnicodeString DecryptPassword(RawByteString Password, UnicodeString Key);
  virtual RawByteString StronglyRecryptPassword(RawByteString Password, UnicodeString Key);

  bool RegistryPathExists(const UnicodeString &RegistryPath);
  bool HasLocalPortNumberLimits() const;
  virtual UnicodeString TemporaryDir(bool Mask = false);
  UnicodeString GetVersionStrHuman() const;

  TUsage *Usage() const { return FUsage.get(); }
  TStorage Storage() const { return FStorage; }
  UnicodeString RegistryStorageKey() const;
  UnicodeString IniFileStorageName() const;
  UnicodeString IniFileStorageNameForReading() const;
  UnicodeString CustomIniFileStorageName() const { return FCustomIniFileStorageName; }
  UnicodeString ExplicitIniFileStorageName() const { return FIniFileStorageName; }
  bool Persistent() const;

  TSshHostCAList *SshHostCAList() const { return FSshHostCAList.get(); }
  const TSshHostCAList *ActiveSshHostCAList() const;
  void SetSshHostCAList(const TSshHostCAList *value);

  int CompoundVersion = 0;
  bool CollectUsage = true;
  bool ForceSave = false;
  bool Scripting = false;
  UnicodeString RandomSeedFile;
  UnicodeString LegacySshStorageKey;
  UnicodeString StoredSessionsSubKey;
  UnicodeString CertificateStorage;
  UnicodeString AWSAPI;
  UnicodeString ChecksumCommands;
  int LocalPortNumberMin = 0;
  int LocalPortNumberMax = 0;
  int QueueTransfersLimit = 0;
  bool SshHostCAsFromLegacyBackend = false;
  int HttpsCertificateValidation = 0;
  UnicodeString SynchronizationChecksumAlgs;

private:
  TStorage FStorage = stDetect;
  bool FDontSave = false;
  bool FChanged = false;
  int FUpdating = 0;
  UnicodeString FCustomIniFileStorageName;
  UnicodeString FIniFileStorageName;
  UnicodeString FVirtualIniFileStorageName;
  std::unique_ptr<TUsage> FUsage;
  std::unique_ptr<TSshHostCAList> FSshHostCAList;
  std::unique_ptr<TSshHostCAList> FLegacyBackendSshHostCAList;

  void Changed();
  void SaveData(THierarchicalStorage *Storage, bool All);
  void LoadData(THierarchicalStorage *Storage);
  UnicodeString GetIniFileStorageName(bool ReadingOnly) const;
};

class TShortCuts {
public:
  void Add(int ShortCut);
  bool Has(int ShortCut) const;

private:
  std::set<int> FShortCuts;
};

extern const UnicodeString OriginalLegacySshStorageKey;
extern const UnicodeString KittyRegistryStorageKey;
extern const UnicodeString OriginalSshClientExecutable;
extern const UnicodeString KittyExecutable;

extern const UnicodeString Sha1ChecksumAlg;
extern const UnicodeString Sha224ChecksumAlg;
extern const UnicodeString Sha256ChecksumAlg;
extern const UnicodeString Sha384ChecksumAlg;
extern const UnicodeString Sha512ChecksumAlg;
extern const UnicodeString Md5ChecksumAlg;
extern const UnicodeString Crc32ChecksumAlg;
extern const UnicodeString SshFingerprintType;
extern const UnicodeString TlsFingerprintType;
extern const UnicodeString FtpsCertificateStorageKey;
extern const UnicodeString HttpsCertificateStorageKey;
extern const int BelowNormalLogLevels;
extern const UnicodeString OpensshFolderName;
extern const UnicodeString OpensshAuthorizedKeysFileName;

} // namespace linscp
