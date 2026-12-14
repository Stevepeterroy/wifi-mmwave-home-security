#include "../rd60_wifi/chunk_writer.h"
#include <cassert>
#include <vector>
int main() {
  std::vector<uint8_t> input(17000), output;
  for(size_t i=0;i<input.size();i++)input[i]=(uint8_t)(i%251);
  size_t calls=0;
  auto sender=[&](const uint8_t* bytes,size_t length)->size_t {
    assert(length<=512);calls++;
    // Also exercise short successful writes, as permitted by Stream.
    size_t actual=length>200?200:length;
    output.insert(output.end(),bytes,bytes+actual);return actual;
  };
  assert(writeBounded(input.data(),input.size(),sender)==input.size());
  assert(output==input && calls>1);
  size_t attempts=0;
  auto failed=[&](const uint8_t*,size_t)->size_t {attempts++;return 0;};
  assert(writeBounded(input.data(),input.size(),failed)==0 && attempts==1);
}
