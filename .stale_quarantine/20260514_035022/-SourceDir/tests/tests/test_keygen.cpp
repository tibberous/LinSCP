#include "linscp/KeyGen.h"
#include <cassert>
#include <filesystem>

using namespace linscp;

static int callbacks = 0;
static void generated(TKeyGenerator *, int, int, TKeyGenerationComplete complete) { if (complete == kgSuccess) ++callbacks; }

int main() {
  TKeyGenerator gen;
  gen.SetKeySize(512);
  gen.SetComment("lin-key");
  gen.SetOnGenerating(generated);
  for (int i = 0; i < gen.EntropyRequired(); ++i) gen.AddEntropy(static_cast<TEntropyBit>(i));
  assert(gen.State() == kgInitialized);
  gen.Generate();
  assert(gen.State() == kgComplete);
  assert(gen.PercentGenerated() == 100);
  assert(gen.PublicKey().Pos("ssh-rsa") == 1);
  assert(!gen.Fingerprint().IsEmpty());
  assert(callbacks == 1);
  std::filesystem::path out = std::filesystem::temp_directory_path() / "linscp-keygen-test.key";
  gen.SaveKey(AnsiString(out.string()), "secret", kfOpenSSH);
  assert(std::filesystem::exists(out));
  std::filesystem::remove(out);
  return 0;
}
