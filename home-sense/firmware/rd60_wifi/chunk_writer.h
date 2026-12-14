#pragma once
#include <stddef.h>
#include <stdint.h>

template<class Send>
size_t writeBounded(const uint8_t* data, size_t length, Send send) {
  size_t offset = 0;
  while (offset < length) {
    size_t chunk = length-offset < 512 ? length-offset : 512;
    size_t written = send(data+offset,chunk);
    if (!written || written > chunk) break;
    offset += written;
  }
  return offset;
}
