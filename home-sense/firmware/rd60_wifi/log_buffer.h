#pragma once
#include <stddef.h>
#include <stdint.h>

// Caller serializes access. Storage is supplied by the target (PSRAM on ESP32-S3).
struct LogByte { uint32_t receivedMs; uint8_t value; };
class LogBuffer {
  LogByte* bytes_ = nullptr;
  size_t capacity_ = 0, head_ = 0, tail_ = 0, count_ = 0;
 public:
  void begin(LogByte* bytes, size_t capacity) { bytes_ = bytes; capacity_ = capacity; head_ = tail_ = count_ = 0; }
  bool append(const uint8_t* data, size_t length, uint32_t now) {
    if (!bytes_ || length > capacity_ - count_) return false;
    for (size_t i = 0; i < length; ++i) {
      bytes_[tail_] = {now, data[i]};
      if (++tail_ == capacity_) tail_ = 0;
    }
    count_ += length;
    return true;
  }
  size_t take(char* output, size_t maximum, uint32_t& oldest) {
    size_t length = count_ < maximum ? count_ : maximum;
    if (length) oldest = bytes_[head_].receivedMs;
    for (size_t i = 0; i < length; ++i) {
      output[i] = (char)bytes_[head_].value;
      if (++head_ == capacity_) head_ = 0;
    }
    count_ -= length;
    return length;
  }
};
