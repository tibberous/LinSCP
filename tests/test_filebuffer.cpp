#include "linscp/FileBuffer.h"
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <algorithm>

using namespace linscp;

static void require(bool ok, const char *message) {
  if (!ok) {
    throw std::runtime_error(message);
  }
}

static std::string g_callback_source;

static size_t transfer_in_callback(TObject *, unsigned char *data, size_t len) {
  const size_t count = std::min(len, g_callback_source.size());
  std::memcpy(data, g_callback_source.data(), count);
  return count;
}

int main() {
  TFileBuffer buffer;
  bool token = false;

  const char initial[] = "alpha\nbeta\x1A";
  buffer.Insert(0, initial, static_cast<int>(std::strlen(initial)));
  buffer.Convert(eolLF, eolCRLF, cpRemoveCtrlZ, token);
  require(buffer.Size() == 11, "LF to CRLF conversion should grow one byte and remove Ctrl-Z");
  require(std::string(buffer.Data(), static_cast<size_t>(buffer.Size())) == "alpha\r\nbeta", "unexpected converted data");

  buffer.Reset();
  TMemoryStream out;
  buffer.WriteToStream(&out, static_cast<DWORD>(buffer.Size()));
  require(out.Size() == buffer.Size(), "WriteToStream should copy all bytes");
  require(std::string(out.Memory(), static_cast<size_t>(out.Size())) == "alpha\r\nbeta", "stream copy mismatch");

  TFileBuffer fromCallback;
  g_callback_source = "callback-data";
  fromCallback.LoadFromIn(&transfer_in_callback, nullptr, 64);
  require(fromCallback.Size() == static_cast<int>(g_callback_source.size()), "LoadFromIn should trim to actual callback bytes");
  require(std::string(fromCallback.Data(), static_cast<size_t>(fromCallback.Size())) == g_callback_source, "LoadFromIn payload mismatch");

  TFileBuffer crlf;
  const char crlfInput[] = "one\r\ntwo\r\n";
  crlf.Insert(0, crlfInput, static_cast<int>(std::strlen(crlfInput)));
  crlf.Convert(eolCRLF, eolLF, 0, token);
  require(std::string(crlf.Data(), static_cast<size_t>(crlf.Size())) == "one\ntwo\n", "CRLF to LF conversion failed");

  std::cout << "LinSCP FileBuffer port smoke test passed" << std::endl;
  return 0;
}
