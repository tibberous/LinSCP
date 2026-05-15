#pragma once

#include "linscp/Compat.h"
#include "linscp/FileBuffer.h"
#include "linscp/SessionData.h"

namespace linscp {

enum TKeyType {
  ktUnopenable, ktUnknown,
  ktSSH1, ktSSH2,
  ktOpenSSHAuto, ktOpenSSHPEM, ktOpenSSHNew, ktSSHCom,
  ktSSH1Public, ktSSH2PublicRFC4716, ktSSH2PublicOpenSSH
};

struct TPrivateKey : public TObject {
  TKeyType Type = ktUnknown;
  UnicodeString FileName;
  UnicodeString Comment;
  RawByteString Payload;
};

extern const UnicodeString PpkKeyExt;

TKeyType KeyType(UnicodeString FileName);
bool IsKeyEncrypted(TKeyType KeyType, const UnicodeString &FileName, UnicodeString &Comment);
TPrivateKey *LoadKey(TKeyType KeyType, const UnicodeString &FileName, const UnicodeString &Passphrase);
UnicodeString TestKey(TKeyType KeyType, const UnicodeString &FileName);
void ChangeKeyComment(TPrivateKey *PrivateKey, const UnicodeString &Comment);
void AddCertificateToKey(TPrivateKey *PrivateKey, const UnicodeString &CertificateFileName);
void SaveKey(TKeyType KeyType, const UnicodeString &FileName, const UnicodeString &Passphrase, TPrivateKey *PrivateKey);
void FreeKey(TPrivateKey *PrivateKey);
RawByteString LoadPublicKey(const UnicodeString &FileName, UnicodeString &Algorithm, UnicodeString &Comment, bool &HasCertificate);
UnicodeString GetPublicKeyLine(const UnicodeString &FileName, UnicodeString &Comment, bool &HasCertificate);
bool HasGSSAPI(UnicodeString CustomPath);
void AES256EncodeWithMAC(char *Data, size_t Len, const char *Password, size_t PasswordLen, const char *Salt);
void NormalizeFingerprint(UnicodeString &Fingerprint, UnicodeString &KeyName);
UnicodeString KeyTypeFromFingerprint(UnicodeString Fingerprint);
UnicodeString GetSshBackendVersion();
UnicodeString Sha256(const char *Data, size_t Size);
UnicodeString CalculateFileChecksum(TStream *Stream, const UnicodeString &Alg);
UnicodeString ParseOpenSshPubLine(const UnicodeString &Line, const void *&Algorithm);
void ParseCertificatePublicKey(const UnicodeString &Str, RawByteString &PublicKey, UnicodeString &Fingerprint);
bool IsCertificateValidityExpressionValid(const UnicodeString &Str, UnicodeString &Error, int &ErrorStart, int &ErrorLen);
bool IsOpenSSH(const UnicodeString &SshImplementation);
TStrings *SshCipherList();
TStrings *SshKexList();
int HostKeyToSshBackend(THostKey HostKey);
TStrings *SshHostKeyList();
TStrings *SshMacList();
void SaveAsSshBackendSession(const UnicodeString &Name, TSessionData *Data);
class THierarchicalStorage;
void WriteSshBackendSettings(THierarchicalStorage *Storage, const UnicodeString &Settings);
void SaveSshBackendDefaults(const UnicodeString &Name);
bool RandomSeedExists();

} // namespace linscp
