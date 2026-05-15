#pragma once

#include "linscp/Compat.h"
#include <cstddef>
#include <vector>

namespace linscp {

extern const wchar_t *EOLTypeNames;
enum TEOLType { eolLF, eolCRLF, eolCR };

constexpr int cpRemoveCtrlZ = 0x01;
constexpr int cpRemoveBOM = 0x02;

using TFileBufferTransferOutEvent = void (*)(TObject *sender, const unsigned char *data, size_t len);
using TFileBufferTransferInEvent = size_t (*)(TObject *sender, unsigned char *data, size_t len);

enum TSeekOrigin { soFromBeginning, soFromCurrent, soFromEnd };

class TStream : public TObject {
public:
  ~TStream() override = default;

  virtual int Read(void *buffer, int count) = 0;
  virtual int Write(const void *buffer, int count) = 0;

  void ReadBuffer(void *buffer, int count);
  void WriteBuffer(const void *buffer, int count);
};

class TMemoryStream : public TStream {
public:
  TMemoryStream() = default;

  int Read(void *buffer, int count) override;
  int Write(const void *buffer, int count) override;
  void Seek(int offset, TSeekOrigin origin);

  void SetSize(int value);
  int Size() const { return static_cast<int>(memory_.size()); }
  int Position() const { return position_; }
  void SetPosition(int value);
  char *Memory() { return memory_.empty() ? nullptr : memory_.data(); }
  const char *Memory() const { return memory_.empty() ? nullptr : memory_.data(); }

private:
  std::vector<char> memory_;
  int position_ = 0;
};

class TFileBuffer {
public:
  TFileBuffer();
  virtual ~TFileBuffer();

  void Convert(const char *source, const char *dest, int params, bool &token);
  void Convert(TEOLType source, TEOLType dest, int params, bool &token);
  void Convert(const char *source, TEOLType dest, int params, bool &token);
  void Convert(TEOLType source, const char *dest, int params, bool &token);
  void Insert(int index, const char *buf, int len);
  void Delete(int index, int len);
  DWORD LoadStream(TStream *stream, DWORD len, bool forceLen);
  DWORD ReadStream(TStream *stream, DWORD len, bool forceLen);
  DWORD LoadFromIn(TFileBufferTransferInEvent onTransferIn, TObject *sender, DWORD len);
  void WriteToStream(TStream *stream, DWORD len);
  void WriteToOut(TFileBufferTransferOutEvent onTransferOut, TObject *sender, DWORD len);
  void Reset();

  TMemoryStream *Memory() const { return memory_; }
  char *Data() const { return memory_->Memory(); }
  char *Pointer() const { return Data() + Position(); }
  int Size() const { return size_; }
  void SetSize(int value);
  int Position() const { return memory_->Position(); }

private:
  TMemoryStream *memory_;
  int size_ = 0;

  void NeedSpace(DWORD size);
  void ProcessRead(DWORD len, DWORD result);
};

class TSafeHandleStream : public TStream {
public:
  explicit TSafeHandleStream(int handle);
  ~TSafeHandleStream() override;

  static TSafeHandleStream *CreateFromFile(const UnicodeString &fileName, unsigned short mode);
  int Read(void *buffer, int count) override;
  int Write(const void *buffer, int count) override;
  int Handle() const { return handle_; }

private:
  int handle_ = -1;
};

const char *EOLToStr(TEOLType eolType);

} // namespace linscp
