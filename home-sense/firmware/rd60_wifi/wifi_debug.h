#pragma once
#include <Arduino.h>
#include <stdarg.h>
// USB is optional: only this disposable debug task may wait on its driver.
struct WifiDebugLine { char text[384]; };
static QueueHandle_t wifiDebugQueue;
static void wifiDebugTask(void*) {
  WifiDebugLine line;
  for (;;) if (xQueueReceive(wifiDebugQueue, &line, portMAX_DELAY) == pdTRUE) {
    if (::Serial) { ::Serial.print(line.text); if (!strchr(line.text, '\n')) ::Serial.println(); }
  }
}
static void beginWifiDebug() {
  wifiDebugQueue = xQueueCreate(8, sizeof(WifiDebugLine));
  if (wifiDebugQueue && xTaskCreate(wifiDebugTask, "haven_debug", 4096, nullptr, 1, nullptr) != pdPASS) {
    vQueueDelete(wifiDebugQueue); wifiDebugQueue = nullptr;
  }
}
static void wifiDebugf(const char* format, ...) {
  if (!wifiDebugQueue) return;
  WifiDebugLine line = {};
  va_list args; va_start(args, format);
  vsnprintf(line.text, sizeof(line.text), format, args); va_end(args);
  xQueueSend(wifiDebugQueue, &line, 0); // Drop debug output rather than block sensing.
}
