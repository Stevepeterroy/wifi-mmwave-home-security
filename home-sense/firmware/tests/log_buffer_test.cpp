#include "../rd60_wifi/log_buffer.h"
#include <cassert>
#include <cstring>
int main() {
  LogByte storage[8];LogBuffer ring;ring.begin(storage,8);char out[9]={};uint32_t oldest=0;
  assert(ring.append((const uint8_t*)"old",3,100));
  assert(ring.append((const uint8_t*)"new",3,900));
  assert(ring.take(out,3,oldest)==3 && oldest==100 && !memcmp(out,"old",3));
  // Consuming old bytes must not make the newer remainder inherit their age.
  assert(ring.take(out,3,oldest)==3 && oldest==900 && !memcmp(out,"new",3));
  assert(ring.append((const uint8_t*)"12345678",8,1200));
  assert(!ring.append((const uint8_t*)"overflow",8,1300));
  assert(ring.take(out,8,oldest)==8 && oldest==1200 && !memcmp(out,"12345678",8));
  // Repeated partial reads across wrap preserve both bytes and real arrival times.
  for (unsigned i=0;i<30;i++) {
    assert(ring.append((const uint8_t*)"ab",2,2000+i));
    assert(ring.take(out,2,oldest)==2 && oldest==2000+i && !memcmp(out,"ab",2));
  }
  assert(ring.take(out,8,oldest)==0);
}
