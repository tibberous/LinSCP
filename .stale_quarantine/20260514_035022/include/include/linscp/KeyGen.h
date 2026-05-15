#pragma once

#include "linscp/Compat.h"
#include "linscp/Common.h"

#include <vector>

namespace linscp {

enum TKeyType { ktRSA1, ktRSA2, ktDSA };
using TEntropyBit = unsigned;
enum TKeyGeneratorState { kgInitializing, kgInitialized, kgGenerating, kgComplete };
enum TKeyGenerationComplete { kgInProgress, kgSuccess, kgFailure };
enum TKeyFormat { kfPpk, kfOpenSSH, kfSSHCom };

class TKeyGenerator : public TObject {
public:
  using TKeyGeneratorGenerating = void (*)(TKeyGenerator *generator, int range, int position, TKeyGenerationComplete complete);

  TKeyGenerator();
  ~TKeyGenerator() override = default;
  void AddEntropy(TEntropyBit entropy);
  void Generate();
  void SaveKey(const AnsiString &fileName, const AnsiString &passphrase, TKeyFormat format);
  void StartGenerationThread();

  AnsiString AuthorizedKeysLine() const;
  const AnsiString &Comment() const { return FComment; }
  void SetComment(AnsiString value);
  int EntropyGot() const { return FEntropyGot; }
  int EntropyRequired() const { return FEntropyRequired; }
  AnsiString Fingerprint() const;
  bool IsSSH2() const;
  TKeyGeneratorState State() const { return FState; }
  int KeySize() const { return FKeySize; }
  void SetKeySize(int value);
  TKeyType KeyType() const { return FKeyType; }
  void SetKeyType(TKeyType value);
  void SetOnGenerating(TKeyGeneratorGenerating value) { FOnGenerating = value; }
  int PercentGenerated() const;
  AnsiString PublicKey() const;

private:
  void CompleteFakeKey();

  AnsiString FComment;
  int FKeySize = 1024;
  TKeyType FKeyType = ktRSA2;
  std::vector<TEntropyBit> FEntropy;
  int FEntropyGot = 0;
  int FEntropyRequired = 1024;
  mutable AnsiString FFingerprint;
  TKeyGeneratorState FState = kgInitializing;
  int FGenerationRange = 100;
  int FGenerationPosition = 0;
  TKeyGeneratorGenerating FOnGenerating = nullptr;
  mutable AnsiString FPublicKey;
};

} // namespace linscp
