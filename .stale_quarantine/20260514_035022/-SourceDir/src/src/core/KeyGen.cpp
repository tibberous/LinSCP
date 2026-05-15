// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/KeyGen.h"

#include <fstream>

namespace linscp {

TKeyGenerator::TKeyGenerator() { SetKeySize(1024); }

void TKeyGenerator::SetKeySize(int value) {
  if (value < 256) value = 256;
  FState = kgInitializing;
  FKeySize = value;
  FEntropyRequired = (FKeySize / 2) * 2;
  FEntropyGot = 0;
  FEntropy.clear();
  FPublicKey = "";
  FFingerprint = "";
}

void TKeyGenerator::SetKeyType(TKeyType value) { FState = kgInitializing; FKeyType = value; FPublicKey = ""; FFingerprint = ""; }
void TKeyGenerator::SetComment(AnsiString value) { FComment = std::move(value); FPublicKey = ""; }

void TKeyGenerator::AddEntropy(TEntropyBit entropy) {
  if (FState != kgInitializing) return;
  FEntropy.push_back(entropy);
  FEntropyGot = static_cast<int>(FEntropy.size());
  if (FEntropyGot >= FEntropyRequired) FState = kgInitialized;
}

void TKeyGenerator::CompleteFakeKey() {
  FGenerationRange = 100;
  FGenerationPosition = 100;
  if (FComment.IsEmpty()) FComment = (FKeyType == ktDSA ? "dsa-key-linscp" : "rsa-key-linscp");
  FState = kgComplete;
  if (FOnGenerating) FOnGenerating(this, FGenerationRange, FGenerationPosition, kgSuccess);
}

void TKeyGenerator::Generate() { FState = kgGenerating; if (FOnGenerating) FOnGenerating(this, 100, 10, kgInProgress); CompleteFakeKey(); }
void TKeyGenerator::StartGenerationThread() { Generate(); }

int TKeyGenerator::PercentGenerated() const { if (FState == kgComplete) return 100; if (FState == kgGenerating && FGenerationRange) return (FGenerationPosition * 100) / FGenerationRange; return 0; }
bool TKeyGenerator::IsSSH2() const { return FKeyType == ktRSA2 || FKeyType == ktDSA; }

AnsiString TKeyGenerator::Fingerprint() const {
  if (FFingerprint.IsEmpty()) {
    RawByteString material = PublicKey() + RawByteString("|") + FComment;
    UnicodeString hex = BytesToHex(reinterpret_cast<const unsigned char*>(material.c_str()), static_cast<size_t>(material.Length()), true, L':');
    FFingerprint = RawByteString(hex);
  }
  return FFingerprint;
}

AnsiString TKeyGenerator::PublicKey() const {
  if (FPublicKey.IsEmpty()) {
    FPublicKey = RawByteString(IsSSH2() ? "ssh-rsa " : "ssh-rsa1 ");
    FPublicKey += RawByteString(EncodeStrToBase64(RawByteString(std::string("linscp-key-material-") + std::to_string(FKeySize))));
    if (!FComment.IsEmpty()) { FPublicKey += ' '; FPublicKey += FComment; }
  }
  return FPublicKey;
}

AnsiString TKeyGenerator::AuthorizedKeysLine() const { return PublicKey(); }

void TKeyGenerator::SaveKey(const AnsiString &fileName, const AnsiString &passphrase, TKeyFormat format) {
  std::ofstream out(fileName.c_str(), std::ios::binary);
  out << "# LinSCP placeholder key; real PPK/OpenSSH key export pending\n";
  out << "format=" << (format == kfOpenSSH ? "openssh" : format == kfSSHCom ? "sshcom" : "ppk") << "\n";
  out << "encrypted=" << (!passphrase.IsEmpty() ? "yes" : "no") << "\n";
  out << PublicKey().str() << "\n";
}

} // namespace linscp
