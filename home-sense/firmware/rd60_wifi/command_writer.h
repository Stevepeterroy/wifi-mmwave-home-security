#pragma once
#include <stddef.h>
#include <stdint.h>
// Give the radar's command parser time between bytes. Never retry a partial
// command here: a failed write must be surfaced to the operator.
template<class Writer, class Pause>
bool writeRadarCommand(const char* text, size_t length, Writer write, Pause pause) {
  if (!text || !length || length > 128) return false;
  for (size_t i=0;i<length+2;i++) {
    uint8_t value=i<length?(uint8_t)text[i]:(i==length?'\r':'\n');
    if (write(value)!=1) return false;
    pause(3);
  }
  return true;
}

// Cancel a scan deadline only after the stop command actually succeeds.
struct RadarStopGuard {
  bool pending = false;
  void sent(bool isStop) { pending = isStop; }
  bool reply(bool success, bool failure) {
    if (!pending) return false;
    if (success || failure) pending = false;
    return success;
  }
};
