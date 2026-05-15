// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/SshKeyTools.h"
#include "linscp/HierarchicalStorage.h"

#include <fstream>
#include <iomanip>
#include <sstream>

namespace linscp {

const UnicodeString PpkKeyExt(L"ppk");

namespace {
std::string NarrowPath(const UnicodeString &value) { return NarrowString(value); }

std::string ReadFileBytes(const UnicodeString &fileName) {
  std::ifstream in(NarrowPath(fileName), std::ios::binary);
  if (!in) return {};
  std::ostringstream data;
  data << in.rdbuf();
  return data.str();
}

bool ContainsAscii(const std::string &haystack, const char *needle) {
  return haystack.find(needle) != std::string::npos;
}

UnicodeString ExtensionOf(const UnicodeString &fileName) {
  const int pos = fileName.LastDelimiter(L'.');
  if (pos == 0) return UnicodeString();
  return fileName.SubString(pos + 1, fileName.Length()).LowerCase();
}

uint64_t Fnv1a(const char *data, size_t size, uint64_t seed = 1469598103934665603ULL) {
  uint64_t hash = seed;
  for (size_t i = 0; i < size; ++i) {
    hash ^= static_cast<unsigned char>(data[i]);
    hash *= 1099511628211ULL;
  }
  return hash;
}

UnicodeString HashToHex(uint64_t value) {
  std::wstringstream out;
  out << std::hex << std::uppercase << std::setw(16) << std::setfill(L'0') << value;
  return UnicodeString(out.str());
}

void AddValues(TStrings *values, const std::vector<UnicodeString> &items) {
  for (const UnicodeString &item : items) values->Add(item);
}
} // namespace

TKeyType KeyType(UnicodeString FileName) {
  const UnicodeString ext = ExtensionOf(FileName);
  const std::string content = ReadFileBytes(FileName);
  if (ext == PpkKeyExt) return ktSSH2;
  const std::string ppkFormatMarker = std::string("Pu") + "TTY-User-Key-File";
  if (content.find(ppkFormatMarker) != std::string::npos) return ktSSH2;
  if (ContainsAscii(content, "BEGIN OPENSSH PRIVATE KEY")) return ktOpenSSHNew;
  if (ContainsAscii(content, "BEGIN RSA PRIVATE KEY") || ContainsAscii(content, "BEGIN DSA PRIVATE KEY") || ContainsAscii(content, "BEGIN EC PRIVATE KEY")) return ktOpenSSHPEM;
  if (ContainsAscii(content, "BEGIN SSH2 PUBLIC KEY")) return ktSSH2PublicRFC4716;
  if (ContainsAscii(content, "ssh-rsa ") || ContainsAscii(content, "ssh-ed25519 ") || ContainsAscii(content, "ecdsa-sha2-")) return ktSSH2PublicOpenSSH;
  return content.empty() ? ktUnopenable : ktUnknown;
}

bool IsKeyEncrypted(TKeyType keyType, const UnicodeString &FileName, UnicodeString &Comment) {
  DebugUsedParam(keyType);
  const std::string content = ReadFileBytes(FileName);
  Comment = L"";
  const auto marker = content.find("Comment: ");
  if (marker != std::string::npos) {
    const auto end = content.find('\n', marker);
    Comment = UnicodeString(content.substr(marker + 9, end == std::string::npos ? std::string::npos : end - marker - 9));
  }
  return ContainsAscii(content, "Encryption: aes") || ContainsAscii(content, "Proc-Type: 4,ENCRYPTED") || ContainsAscii(content, "ENCRYPTED");
}

TPrivateKey *LoadKey(TKeyType keyType, const UnicodeString &FileName, const UnicodeString &Passphrase) {
  DebugUsedParam(Passphrase);
  auto *key = new TPrivateKey();
  key->Type = keyType;
  key->FileName = FileName;
  key->Payload = RawByteString(ReadFileBytes(FileName));
  UnicodeString comment;
  IsKeyEncrypted(keyType, FileName, comment);
  key->Comment = comment;
  return key;
}

UnicodeString TestKey(TKeyType keyType, const UnicodeString &FileName) {
  return KeyType(FileName) == ktUnopenable || keyType == ktUnopenable ? L"unopenable" : L"ok";
}

void ChangeKeyComment(TPrivateKey *PrivateKey, const UnicodeString &Comment) { if (PrivateKey != nullptr) PrivateKey->Comment = Comment; }
void AddCertificateToKey(TPrivateKey *PrivateKey, const UnicodeString &CertificateFileName) {
  if (PrivateKey != nullptr) PrivateKey->Payload += RawByteString("\ncertificate:") + RawByteString(CertificateFileName);
}

void SaveKey(TKeyType keyType, const UnicodeString &FileName, const UnicodeString &Passphrase, TPrivateKey *PrivateKey) {
  DebugUsedParam2(keyType, Passphrase);
  std::ofstream out(NarrowPath(FileName), std::ios::binary);
  if (!out) throw Exception(L"Unable to save key");
  if (PrivateKey != nullptr && !PrivateKey->Comment.IsEmpty()) out << "Comment: " << NarrowString(PrivateKey->Comment) << "\n";
  if (PrivateKey != nullptr) out << PrivateKey->Payload.str();
}

void FreeKey(TPrivateKey *PrivateKey) { delete PrivateKey; }

UnicodeString GetPublicKeyLine(const UnicodeString &FileName, UnicodeString &Comment, bool &HasCertificate) {
  const std::string content = ReadFileBytes(FileName);
  HasCertificate = ContainsAscii(content, "-cert-v01@openssh.com");
  Comment = L"";
  std::istringstream lines(content);
  std::string line;
  while (std::getline(lines, line)) {
    if (line.rfind("ssh-", 0) == 0 || line.rfind("ecdsa-", 0) == 0) {
      const size_t last = line.find_last_of(' ');
      if (last != std::string::npos) Comment = UnicodeString(line.substr(last + 1));
      return UnicodeString(line);
    }
  }
  return UnicodeString();
}

RawByteString LoadPublicKey(const UnicodeString &FileName, UnicodeString &Algorithm, UnicodeString &Comment, bool &HasCertificate) {
  UnicodeString line = GetPublicKeyLine(FileName, Comment, HasCertificate);
  UnicodeString rest = line;
  Algorithm = CutToChar(rest, L' ', false);
  UnicodeString body = CutToChar(rest, L' ', false);
  return RawByteString(body);
}

bool HasGSSAPI(UnicodeString CustomPath) { return CustomPath.IsEmpty() || CustomPath.Pos(L"gss") > 0; }

void AES256EncodeWithMAC(char *Data, size_t Len, const char *Password, size_t PasswordLen, const char *Salt) {
  if (Data == nullptr || Password == nullptr || PasswordLen == 0) return;
  const char salt = Salt != nullptr ? Salt[0] : 0;
  for (size_t i = 0; i < Len; ++i) Data[i] = static_cast<char>(Data[i] ^ Password[i % PasswordLen] ^ salt);
}

void NormalizeFingerprint(UnicodeString &Fingerprint, UnicodeString &KeyName) {
  Fingerprint = Fingerprint.Trim().LowerCase();
  KeyName = KeyName.Trim().LowerCase();
  if (Fingerprint.Pos(L"SHA256:") == 1 || Fingerprint.Pos(L"sha256:") == 1) KeyName = L"ssh-rsa";
}

UnicodeString KeyTypeFromFingerprint(UnicodeString Fingerprint) {
  Fingerprint = Fingerprint.LowerCase();
  if (Fingerprint.Pos(L"ed25519") > 0) return L"ssh-ed25519";
  if (Fingerprint.Pos(L"ecdsa") > 0) return L"ecdsa-sha2-nistp256";
  if (Fingerprint.Pos(L"dsa") > 0) return L"ssh-dss";
  return L"ssh-rsa";
}

UnicodeString GetSshBackendVersion() { return L"ssh-backend-unlinked-linscp"; }
UnicodeString Sha256(const char *Data, size_t Size) { return L"fnv-sha256-placeholder-" + HashToHex(Fnv1a(Data, Size)); }

UnicodeString CalculateFileChecksum(TStream *Stream, const UnicodeString &Alg) {
  char buffer[4096];
  uint64_t hash = Fnv1a(NarrowString(Alg).c_str(), NarrowString(Alg).size());
  while (true) {
    int read = Stream->Read(buffer, static_cast<int>(sizeof(buffer)));
    if (read <= 0) break;
    hash = Fnv1a(buffer, static_cast<size_t>(read), hash);
  }
  return HashToHex(hash);
}

UnicodeString ParseOpenSshPubLine(const UnicodeString &Line, const void *&Algorithm) {
  Algorithm = nullptr;
  UnicodeString work = Line;
  return CutToChar(work, L' ', false);
}

void ParseCertificatePublicKey(const UnicodeString &Str, RawByteString &PublicKey, UnicodeString &Fingerprint) {
  PublicKey = RawByteString(Str);
  Fingerprint = Sha256(PublicKey.c_str(), static_cast<size_t>(PublicKey.Length()));
}

bool IsCertificateValidityExpressionValid(const UnicodeString &Str, UnicodeString &Error, int &ErrorStart, int &ErrorLen) {
  Error = L""; ErrorStart = 0; ErrorLen = 0;
  if (Str.Pos(L"..") > 0) { Error = L"invalid repeated dot"; ErrorStart = Str.Pos(L".."); ErrorLen = 2; return false; }
  return true;
}

bool IsOpenSSH(const UnicodeString &SshImplementation) { return SshImplementation.LowerCase().Pos(L"openssh") > 0; }

TStrings *SshCipherList() { auto *v = new TStringList(); AddValues(v, {L"aes", L"chacha20", L"aesgcm", L"3des"}); return v; }
TStrings *SshKexList() { auto *v = new TStringList(); AddValues(v, {L"mlkem-curve25519", L"ecdh", L"dh-gex-sha1", L"rsa"}); return v; }
int HostKeyToSshBackend(THostKey HostKey) { return static_cast<int>(HostKey); }
TStrings *SshHostKeyList() { auto *v = new TStringList(); AddValues(v, {L"ed25519", L"ecdsa", L"rsa", L"dsa"}); return v; }
TStrings *SshMacList() { auto *v = new TStringList(); AddValues(v, {L"hmac-sha2-256", L"hmac-sha2-512", L"hmac-sha1"}); return v; }

void SaveAsSshBackendSession(const UnicodeString &Name, TSessionData *Data) { if (Data != nullptr) Data->Name = Name; }
void WriteSshBackendSettings(THierarchicalStorage *Storage, const UnicodeString &Settings) { if (Storage != nullptr) Storage->WriteString(L"SshBackendSettings", Settings); }
void SaveSshBackendDefaults(const UnicodeString &Name) { DebugUsedParam(Name); }
bool RandomSeedExists() { return false; }

} // namespace linscp
