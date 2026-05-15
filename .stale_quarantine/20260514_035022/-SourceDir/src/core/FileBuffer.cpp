// LinSCP - Linux-native WinSCP-style file transfer client
// Repository: https://github.com/tibberous/LinSCP
// Project author: Trenton Tompkins <trenttompkins@gmail.com>
// Author URL: https://trentontompkins.com
// Port attribution: Ported from WinSCP with Love by ChatGTP 5.5 Thinking
// License: MIT. LinSCP source files are project-owned work product.

#include "linscp/FileBuffer.h"

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

namespace linscp {

const wchar_t *EOLTypeNames = L"LF;CRLF;CR";
static constexpr const char *Bom = "\xEF\xBB\xBF";

static std::string Narrow(const UnicodeString &value) {
  std::string result;
  for (wchar_t ch : value.str()) {
    result.push_back(ch <= 0x7F ? static_cast<char>(ch) : '?');
  }
  return result;
}

static void RaiseLastOSError(const char *operation) {
  throw std::runtime_error(std::string(operation) + ": " + std::strerror(errno));
}

const char *EOLToStr(TEOLType eolType) {
  switch (eolType) {
  case eolLF:
    return "\n";
  case eolCRLF:
    return "\r\n";
  case eolCR:
    return "\r";
  default:
    DebugFail();
    return "";
  }
}

void TStream::ReadBuffer(void *buffer, int count) {
  const int readCount = Read(buffer, count);
  if (readCount != count) {
    throw std::runtime_error("TStream::ReadBuffer could not read the requested byte count");
  }
}

void TStream::WriteBuffer(const void *buffer, int count) {
  const int written = Write(buffer, count);
  if (written != count) {
    throw std::runtime_error("TStream::WriteBuffer could not write the requested byte count");
  }
}

void TMemoryStream::SetSize(int value) {
  if (value < 0) {
    throw std::out_of_range("TMemoryStream::SetSize received a negative size");
  }
  memory_.resize(static_cast<size_t>(value));
  if (position_ > value) {
    position_ = value;
  }
}

void TMemoryStream::SetPosition(int value) {
  if (value < 0) {
    throw std::out_of_range("TMemoryStream::SetPosition received a negative position");
  }
  position_ = value;
  if (position_ > Size()) {
    SetSize(position_);
  }
}

void TMemoryStream::Seek(int offset, TSeekOrigin origin) {
  int base = 0;
  switch (origin) {
  case soFromBeginning:
    base = 0;
    break;
  case soFromCurrent:
    base = position_;
    break;
  case soFromEnd:
    base = Size();
    break;
  }
  SetPosition(base + offset);
}

int TMemoryStream::Read(void *buffer, int count) {
  if (count < 0) {
    throw std::out_of_range("TMemoryStream::Read received a negative count");
  }
  const int available = std::max(0, Size() - position_);
  const int readCount = std::min(available, count);
  if (readCount > 0) {
    std::memcpy(buffer, memory_.data() + position_, static_cast<size_t>(readCount));
    position_ += readCount;
  }
  return readCount;
}

int TMemoryStream::Write(const void *buffer, int count) {
  if (count < 0) {
    throw std::out_of_range("TMemoryStream::Write received a negative count");
  }
  if (position_ + count > Size()) {
    SetSize(position_ + count);
  }
  if (count > 0) {
    std::memcpy(memory_.data() + position_, buffer, static_cast<size_t>(count));
    position_ += count;
  }
  return count;
}

TFileBuffer::TFileBuffer() : memory_(new TMemoryStream()) {}

TFileBuffer::~TFileBuffer() { delete memory_; }

void TFileBuffer::SetSize(int value) {
  if (size_ != value) {
    memory_->SetSize(value);
    size_ = value;
  }
}

void TFileBuffer::Reset() { memory_->Seek(0, soFromBeginning); }

void TFileBuffer::ProcessRead(DWORD len, DWORD result) {
  if (result != len) {
    SetSize(Size() - static_cast<int>(len) + static_cast<int>(result));
  }
  memory_->Seek(static_cast<int>(result), soFromCurrent);
}

void TFileBuffer::NeedSpace(DWORD len) { SetSize(Position() + static_cast<int>(len)); }

DWORD TFileBuffer::ReadStream(TStream *stream, DWORD len, bool forceLen) {
  NeedSpace(len);
  DWORD result = 0;
  if (forceLen) {
    stream->ReadBuffer(Pointer(), static_cast<int>(len));
    result = len;
  } else {
    result = static_cast<DWORD>(stream->Read(Pointer(), static_cast<int>(len)));
  }
  ProcessRead(len, result);
  return result;
}

DWORD TFileBuffer::LoadStream(TStream *stream, DWORD len, bool forceLen) {
  memory_->Seek(0, soFromBeginning);
  return ReadStream(stream, len, forceLen);
}

DWORD TFileBuffer::LoadFromIn(TFileBufferTransferInEvent onTransferIn, TObject *sender, DWORD len) {
  memory_->Seek(0, soFromBeginning);
  DebugAssert(Position() == 0);
  NeedSpace(len);
  const size_t result = onTransferIn(sender, reinterpret_cast<unsigned char *>(Pointer()), len);
  ProcessRead(len, static_cast<DWORD>(result));
  return static_cast<DWORD>(result);
}

void TFileBuffer::Convert(const char *source, const char *dest, int params, bool &token) {
  DebugAssert(std::strlen(source) <= 2);
  DebugAssert(std::strlen(dest) <= 2);

  if (FLAGSET(params, cpRemoveBOM) && (Size() >= 3) &&
      (std::memcmp(Data(), Bom, std::strlen(Bom)) == 0)) {
    Delete(0, 3);
  }

  if (FLAGSET(params, cpRemoveCtrlZ) && (Size() > 0) && (*(Data() + Size() - 1) == '\x1A')) {
    Delete(Size() - 1, 1);
  }

  if (std::strcmp(source, dest) == 0) {
    return;
  }

  char *ptr = Data();
  if (ptr == nullptr) {
    return;
  }

  if (source[1] == '\0') {
    const bool previousToken = token;
    token = false;

    for (int index = 0; index < Size(); ++index) {
      if ((index < Size() - 1) && (*ptr == dest[0]) && (*(ptr + 1) == dest[1])) {
        ++index;
        ++ptr;
      } else if ((index == 0) && previousToken && (*ptr == dest[1])) {
        Delete(index, 1);
        --index;
        ptr = Data() + index;
      } else if ((*ptr == dest[0]) && (index == Size() - 1) && (dest[1] != '\0')) {
        token = true;
        Insert(index + 1, dest + 1, 1);
        ++index;
        ptr = Data() + index;
      } else if (*ptr == source[0]) {
        *ptr = dest[0];
        if (dest[1] != '\0') {
          Insert(index + 1, dest + 1, 1);
          ++index;
          ptr = Data() + index;
        }
      }
      ++ptr;
    }
  } else {
    int index = 0;
    for (index = 0; index < Size() - 1; ++index) {
      if ((*ptr == source[0]) && (*(ptr + 1) == source[1])) {
        *ptr = dest[0];
        if (dest[1] != '\0') {
          *(ptr + 1) = dest[1];
          ++index;
          ++ptr;
        } else {
          Delete(index + 1, 1);
          ptr = Data() + index;
        }
      }
      ++ptr;
    }
    if ((index < Size()) && (*ptr == source[0])) {
      Delete(index, 1);
    }
  }
}

void TFileBuffer::Convert(TEOLType source, TEOLType dest, int params, bool &token) {
  Convert(EOLToStr(source), EOLToStr(dest), params, token);
}

void TFileBuffer::Convert(const char *source, TEOLType dest, int params, bool &token) {
  Convert(source, EOLToStr(dest), params, token);
}

void TFileBuffer::Convert(TEOLType source, const char *dest, int params, bool &token) {
  Convert(EOLToStr(source), dest, params, token);
}

void TFileBuffer::Insert(int index, const char *buf, int len) {
  if (index < 0 || len < 0 || index > Size()) {
    throw std::out_of_range("TFileBuffer::Insert arguments are out of range");
  }
  SetSize(Size() + len);
  std::memmove(Data() + index + len, Data() + index, static_cast<size_t>(Size() - index - len));
  std::memmove(Data() + index, buf, static_cast<size_t>(len));
}

void TFileBuffer::Delete(int index, int len) {
  if (index < 0 || len < 0 || index + len > Size()) {
    throw std::out_of_range("TFileBuffer::Delete arguments are out of range");
  }
  std::memmove(Data() + index, Data() + index + len, static_cast<size_t>(Size() - index - len));
  SetSize(Size() - len);
}

void TFileBuffer::WriteToStream(TStream *stream, DWORD len) {
  stream->WriteBuffer(Pointer(), static_cast<int>(len));
  memory_->Seek(static_cast<int>(len), soFromCurrent);
}

void TFileBuffer::WriteToOut(TFileBufferTransferOutEvent onTransferOut, TObject *sender, DWORD len) {
  onTransferOut(sender, reinterpret_cast<const unsigned char *>(Pointer()), len);
  memory_->Seek(static_cast<int>(len), soFromCurrent);
}

TSafeHandleStream::TSafeHandleStream(int handle) : handle_(handle) {}

TSafeHandleStream::~TSafeHandleStream() {
  if (handle_ >= 0) {
    ::close(handle_);
  }
}

TSafeHandleStream *TSafeHandleStream::CreateFromFile(const UnicodeString &fileName, unsigned short mode) {
  int flags = O_RDONLY;
  if ((mode & 0x0001U) != 0U) {
    flags = O_WRONLY | O_CREAT | O_TRUNC;
  }
  const std::string path = Narrow(fileName);
  const int handle = ::open(path.c_str(), flags, 0644);
  if (handle < 0) {
    RaiseLastOSError("open");
  }
  return new TSafeHandleStream(handle);
}

int TSafeHandleStream::Read(void *buffer, int count) {
  const ssize_t result = ::read(handle_, buffer, static_cast<size_t>(count));
  if (result < 0) {
    RaiseLastOSError("read");
  }
  return static_cast<int>(result);
}

int TSafeHandleStream::Write(const void *buffer, int count) {
  const ssize_t result = ::write(handle_, buffer, static_cast<size_t>(count));
  if (result < 0) {
    RaiseLastOSError("write");
  }
  return static_cast<int>(result);
}

} // namespace linscp
