#include "../rd60_wifi/command_writer.h"
#include <cassert>
#include <string>
int main() {
  std::string output;size_t pauses=0;
  auto send=[&](uint8_t byte)->size_t{output.push_back((char)byte);return 1;};
  auto pause=[&](unsigned ms){assert(ms==3);pauses++;};
  std::string command="mmwc stop";
  assert(writeRadarCommand(command.c_str(),command.size(),send,pause));
  assert(output=="mmwc stop\r\n" && pauses==command.size()+2);
  output.clear();size_t attempts=0;pauses=0;
  auto failed=[&](uint8_t byte)->size_t{if(++attempts==4)return 0;output.push_back((char)byte);return 1;};
  assert(!writeRadarCommand(command.c_str(),command.size(),failed,pause));
  assert(attempts==4 && pauses==3 && output=="mmw");
  assert(!writeRadarCommand(command.c_str(),129,send,pause));
  RadarStopGuard guard;
  assert(!guard.reply(true,false)); // An unrelated ACK cannot cancel the watchdog.
  guard.sent(true);assert(!guard.reply(false,false));assert(guard.pending);
  assert(!guard.reply(false,true));assert(!guard.pending); // Failed stop retains deadline.
  guard.sent(true);assert(guard.reply(true,false));assert(!guard.pending);
  guard.sent(true);guard.sent(false);assert(!guard.reply(true,false));
}
