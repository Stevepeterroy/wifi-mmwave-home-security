#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <WiFiClientSecure.h>
#include <WiFiUdp.h>
#include <HTTPClient.h>
#include <atomic>
#include <time.h>
#include "cJSON.h"
#include "mbedtls/base64.h"
#include "mbedtls/md.h"
#include <sys/time.h>
#include "wifi_debug.h"
#include "csi_link.h"
#include "radar_link.h"
#include "log_buffer.h"
#include "chunk_writer.h"
#include "esp_heap_caps.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#ifndef HAVEN_CSI_ONLY
#define HAVEN_CSI_ONLY 0
#endif

// Keep individual TLS records below the observed 4096-byte failure boundary.
class HavenSecureClient : public WiFiClientSecure {
 public:
  size_t write(uint8_t value) override { return write(&value, 1); }
  size_t write(const uint8_t* data, size_t length) override {
    return writeBounded(data, length, [this](const uint8_t* part, size_t size) {
      return WiFiClientSecure::write(part, size);
    });
  }
};

static portMUX_TYPE logMux = portMUX_INITIALIZER_UNLOCKED;
static LogBuffer logBuffer;
static LogByte* logStorage;
static char* logScratch;
static QueueHandle_t incomingCommands;

static std::atomic<bool> linkOverflow{false};
static std::atomic<uint32_t> linkFaultReasons{0};
static void linkFault(uint32_t reason) { linkFaultReasons.fetch_or(reason); linkOverflow = true; }
static std::atomic<bool> diagnosticsReady{false};
static std::atomic<bool> collectWifiLogs{false};
static bool wifiFault = false;
static String pairedModule, pairedToken;
static String enrollmentSecret;
static std::atomic<unsigned int> wifiDisconnectReason{0};
// A private, authenticated LAN clock lets a router without internet bootstrap TLS.
static bool syncLanClock() {
#if defined(HAVEN_TIME_HOST) && defined(HAVEN_TIME_KEY)
  if (WiFi.status() != WL_CONNECTED) return false;
  uint8_t key[32], nonce[8], request[11], reply[51];
  if (strlen(HAVEN_TIME_KEY) != 64) return false;
  for (int i=0;i<32;i++) {
    unsigned int byte=0;
    if (sscanf(HAVEN_TIME_KEY+2*i,"%2x",&byte)!=1) return false;
    key[i]=(uint8_t)byte;
  }
  memcpy(request,"HT1",3);
  for (int i=0;i<8;i++) nonce[i]=(uint8_t)esp_random();
  memcpy(request+3,nonce,8);
  WiFiUDP udp;
  if (!udp.begin(0)) return false;
  if (!udp.beginPacket(HAVEN_TIME_HOST,8767)) { udp.stop(); return false; }
  udp.write(request,sizeof(request));udp.endPacket();
  uint32_t started=millis();bool valid=false;
  while (millis()-started<800) {
    int size=udp.parsePacket();
    if (size==sizeof(reply) && udp.read(reply,sizeof(reply))==sizeof(reply) &&
        !memcmp(reply,request,sizeof(request))) {
      unsigned char mac[32];
      const mbedtls_md_info_t *md=mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
      if (md && mbedtls_md_hmac(md,key,sizeof(key),reply,19,mac)==0 &&
          !memcmp(mac,reply+19,sizeof(mac))) {
        uint64_t epoch=0;
        for (int i=11;i<19;i++) epoch=(epoch<<8)|reply[i];
        if (epoch>=1700000000ULL && epoch<4102444800ULL) {
          timeval tv={(time_t)epoch,0};settimeofday(&tv,nullptr);valid=true;
        }
      }
      break;
    }
    vTaskDelay(pdMS_TO_TICKS(20));
  }
  udp.stop();
  if (valid) wifiDebugf("[WIFI] Authenticated LAN clock ready");
  return valid;
#else
  return false;
#endif
}
static void requestEnrollment() {
  String endpoint = HAVEN_EXCHANGE_URL;
  endpoint.replace("/api/wifi/exchange", "/api/wifi/discover");
  String identity = WiFi.macAddress(); identity.replace(":", "");
  HavenSecureClient tls; tls.setCACert(HAVEN_ROOT_CA);
  HTTPClient http; http.setConnectTimeout(5000); http.setTimeout(3000);
  if (!http.begin(tls, endpoint)) return;
  http.addHeader("Content-Type", "application/json");
  String body = "{\"deviceId\":\"" + identity + "\",\"requestSecret\":\"" + enrollmentSecret + "\"}";
  int enrollmentCode = http.POST(body);
  static uint32_t lastEnrollmentLog = 0;
  if (enrollmentCode != 200 && millis() - lastEnrollmentLog >= 5000) {
    char tlsError[160] = {};
    int tlsCode = tls.lastError(tlsError, sizeof(tlsError));
    wifiDebugf("[WIFI] Enrollment HTTP status=%d tls=%d error=%s epoch=%lld\n", enrollmentCode, tlsCode, tlsError, (long long)time(nullptr));
    lastEnrollmentLog = millis();
  }
  if (enrollmentCode == 200) {
    cJSON* reply = cJSON_Parse(http.getString().c_str());
    cJSON* module = cJSON_GetObjectItemCaseSensitive(reply, "moduleId");
    cJSON* token = cJSON_GetObjectItemCaseSensitive(reply, "deviceToken");
    if (cJSON_IsString(module) && cJSON_IsString(token) && strlen(module->valuestring) <= 100 && strlen(token->valuestring) <= 100) {
      pairedModule = module->valuestring; pairedToken = token->valuestring;
      Preferences saved; saved.begin("haven", false);
      saved.putString("module", pairedModule); saved.putString("token", pairedToken);
      saved.putString("server", HAVEN_EXCHANGE_URL); saved.end();
      wifiDebugf("[WIFI] Device added to Haven");
    }
    cJSON_Delete(reply);
  }
  http.end();
}

// Tee diagnostics without making the acquisition loop wait for HTTPS or USB.
class DiagnosticStream : public Print {
 public:
  using Print::write;
  void begin(unsigned long baud) { ::Serial.begin(baud); }
  int available() { return ::Serial.available(); }
  int read() { return ::Serial.read(); }
  void flush() {} // HTTP delivery happens on a separate task.
  size_t write(uint8_t value) override { return write(&value, 1); }
  size_t write(const uint8_t* data, size_t length) override {
    if (!collectWifiLogs || HAVEN_CSI_ONLY) return length;
    uint32_t received = millis();
    portENTER_CRITICAL(&logMux);
    bool accepted = logBuffer.append(data, length, received);
    portEXIT_CRITICAL(&logMux);
    if (!accepted) linkFault(1); // Bounded log queue full, never a transient mutex wait.
    return length;
  }
};
static DiagnosticStream Diag;

static void wifiTask(void*) {
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t info) {
    wifiDisconnectReason = info.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  int joinStatus = (int)WiFi.begin(HAVEN_WIFI_SSID, HAVEN_WIFI_PASSWORD);
  uint32_t lastJoinAttempt = millis();
  configTime(0, 0, "pool.ntp.org", "time.google.com");
  char boot[33];
  snprintf(boot, sizeof(boot), "%08lx%08lx%08lx%08lx", (unsigned long)esp_random(), (unsigned long)esp_random(), (unsigned long)esp_random(), (unsigned long)esp_random());
  enrollmentSecret = boot;
  uint64_t sequence = 0;
  String pending;
  bool pendingReady = false; // An empty heartbeat is still an in-flight packet.
  uint32_t pendingSince = 0;
  uint32_t lastExchangeMs = 0;
  uint32_t lastNetworkLog = 0;
  uint32_t lastClockAttempt = 0;
  HavenSecureClient tls;
  tls.setCACert(HAVEN_ROOT_CA);
  HTTPClient http;
  http.setReuse(true);
  http.setConnectTimeout(1500); http.setTimeout(1500);
  for (;;) {
    if (millis() - lastNetworkLog >= 5000) {
      wifiDebugf("[WIFI] status=%d ip=%s clock_ready=%u paired=%u begin_status=%d disconnect_reason=%u\n",
        (int)WiFi.status(), WiFi.localIP().toString().c_str(),
        time(nullptr) >= 1700000000, !pairedToken.isEmpty(), joinStatus, wifiDisconnectReason.load());
      wifiDebugf("[WIFI] csi_callbacks=%lu csi_samples=%lu dropped=%lu length=%lu rejected_length=%lu rejected_source=%lu queued=%u heap=%u fault=%lu\n", (unsigned long)csiCallbacks.load(), (unsigned long)csiCount.load(), (unsigned long)csiDropped.load(), (unsigned long)csiLastLength.load(), (unsigned long)csiWrongLength.load(), (unsigned long)csiWrongSource.load(), csiQueue?uxQueueMessagesWaiting(csiQueue):0, ESP.getFreeHeap(), (unsigned long)linkFaultReasons.load());
      lastNetworkLog = millis();
    }
    if (WiFi.status() != WL_CONNECTED && !collectWifiLogs && millis()-lastJoinAttempt >= 20000) {
      // Inspect only the configured SSID. Never log names, passwords or BSSIDs.
      WiFi.disconnect(false, false);
      vTaskDelay(pdMS_TO_TICKS(100));
      int found = WiFi.scanNetworks(false, true, false, 200, 0, HAVEN_WIFI_SSID);
      int best = -1;
      for (int i=0; i<found; ++i) if (WiFi.SSID(i) == HAVEN_WIFI_SSID && (best<0 || WiFi.RSSI(i)>WiFi.RSSI(best))) best=i;
      if (best>=0) wifiDebugf("[WIFI] configured_network_visible=1 channel=%ld rssi=%ld security=%d\n", (long)WiFi.channel(best), (long)WiFi.RSSI(best), (int)WiFi.encryptionType(best));
      else wifiDebugf("[WIFI] configured_network_visible=0 scan_result=%d last_disconnect_reason=%u\n", found, wifiDisconnectReason.load());
      WiFi.scanDelete();
      joinStatus = (int)WiFi.begin(HAVEN_WIFI_SSID, HAVEN_WIFI_PASSWORD);
      lastJoinAttempt = millis();
    }
    if (collectWifiLogs && millis() - lastExchangeMs > 3000) linkFault(4);
    if (WiFi.status()==WL_CONNECTED && time(nullptr)<1700000000 && millis()-lastClockAttempt>=5000) {
      lastClockAttempt=millis();syncLanClock();
    }
    if (!diagnosticsReady || WiFi.status() != WL_CONNECTED || time(nullptr) < 1700000000) {
      vTaskDelay(pdMS_TO_TICKS(200)); continue;
    }
    if (pairedToken.isEmpty()) { requestEnrollment(); vTaskDelay(pdMS_TO_TICKS(2000)); continue; }
    startCsi();
    // Do not collect logs until Haven has accepted this boot. A previous live
    // session can take several seconds to expire after firmware installation.
    if (!pendingReady) {
      uint32_t oldest = millis();
      portENTER_CRITICAL(&logMux);
      size_t count = logBuffer.take(logScratch, 1024, oldest);
      portEXIT_CRITICAL(&logMux);
      logScratch[count] = 0;
      pending = String(logScratch);
      pendingSince = oldest;
      pendingReady = true;
    }
    // Never upload stale logs as fresh observations. Reset Haven and restart ESP.
    if (pending.length() && millis() - pendingSince > 1000) {
      linkFault(2); vTaskDelay(pdMS_TO_TICKS(200)); continue;
    }
    unsigned char encoded[10925]; size_t encodedSize = 0;
    mbedtls_base64_encode(encoded, sizeof(encoded)-1, &encodedSize,
                          (const unsigned char*)pending.c_str(), pending.length());
    encoded[encodedSize] = 0;
    cJSON *packet = cJSON_CreateObject();
    cJSON_AddStringToObject(packet, "sensor_mode", HAVEN_CSI_ONLY ? "csi_only" : "radar");
    cJSON_AddStringToObject(packet, "moduleId", pairedModule.c_str());
    cJSON_AddStringToObject(packet, "boot", boot);
    cJSON_AddNumberToObject(packet, "sequence", (double)sequence);
    cJSON_AddNumberToObject(packet, "age_ms", pending.length() ? millis()-pendingSince : 0);
    cJSON_AddStringToObject(packet, "data", (const char*)encoded);
    cJSON_AddItemToObject(packet,"csi",csiBatch());
    cJSON_AddItemToObject(packet,"radar_uart",radarBatch());
    cJSON_AddNumberToObject(packet,"radar_dropped_bytes",radarDropped.load());
    cJSON_AddNumberToObject(packet,"csi_dropped",csiDropped.load());
    char *payload = cJSON_PrintUnformatted(packet);
    int code = -1; String response;
    if (payload && http.begin(tls, HAVEN_EXCHANGE_URL)) {
      http.addHeader("Content-Type", "application/json");
      http.addHeader("Authorization", String("Bearer ") + pairedToken);
      code = http.POST((uint8_t*)payload, strlen(payload));
      if (code > 0) response = http.getString();
    }
    http.end(); free(payload); cJSON_Delete(packet);
    if (code != 200) wifiDebugf("[WIFI] exchange_http=%d sequence=%llu bytes=%u age_ms=%lu\n", code, (unsigned long long)sequence, pending.length(), (unsigned long)(pending.length()?millis()-pendingSince:0));
    if (code >= 400) {
      cJSON* failure = cJSON_Parse(response.c_str());
      cJSON* detail = cJSON_GetObjectItemCaseSensitive(failure, "error");
      if (cJSON_IsString(detail)) wifiDebugf("[WIFI] server_error=%.120s\n", detail->valuestring);
      cJSON_Delete(failure);
    }

    if (code == 401) {
      // A sensor or pairing may have been removed in Haven. Keep the TLS trust
      // and Wi-Fi configuration, but request explicit enrollment again rather
      // than retrying a revoked credential forever.
      Preferences saved;
      if (saved.begin("haven", false)) {
        saved.remove("module"); saved.remove("token"); saved.remove("server");
        saved.end();
      }
      pairedModule = ""; pairedToken = "";
      collectWifiLogs = false;
      pending = ""; pendingReady = false;
      wifiDebugf("[WIFI] Pairing was rejected; awaiting Haven enrollment");
      vTaskDelay(pdMS_TO_TICKS(2000));
      continue;
    }
    if (code == 200) {
      cJSON *reply = cJSON_Parse(response.c_str());
      cJSON *ack = cJSON_GetObjectItemCaseSensitive(reply, "accepted");
      cJSON *commands = cJSON_GetObjectItemCaseSensitive(reply, "commands");
      if (cJSON_IsNumber(ack) && ack->valuedouble == (double)sequence && cJSON_IsArray(commands)) {
        cJSON *item;
        cJSON_ArrayForEach(item, commands) {
          if (cJSON_IsString(item) && strlen(item->valuestring) < 129) {
            char cmd[129] = {}; strlcpy(cmd, item->valuestring, sizeof(cmd));
            if (xQueueSend(incomingCommands, cmd, 0) != pdTRUE) linkFault(8);
          } else linkFault(16);
        }
        sequence++; pending = ""; pendingReady = false; lastExchangeMs = millis();
        collectWifiLogs = true;
      }
      cJSON_Delete(reply);
    }
    vTaskDelay(pdMS_TO_TICKS(100));
  }
}

static void beginWifiLink() {
  beginWifiDebug();
  logStorage = (LogByte*)heap_caps_malloc(32768 * sizeof(LogByte), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
  logScratch = (char*)malloc(8193);
  if (logStorage) logBuffer.begin(logStorage, 32768);
  incomingCommands = xQueueCreate(32, 129);
  if (!HAVEN_CSI_ONLY) radarQueue=xQueueCreate(8,sizeof(RadarChunk));
  if (!logStorage || !logScratch || !incomingCommands || (!HAVEN_CSI_ONLY && !radarQueue)) { Diag.println("[ERROR] Wi-Fi queue allocation failed"); return; }
  pairedModule = HAVEN_MODULE_ID; pairedToken = HAVEN_DEVICE_TOKEN;
  if (pairedToken.isEmpty()) {
    Preferences saved; saved.begin("haven", true);
    if (saved.getString("server", "") == String(HAVEN_EXCHANGE_URL)) {
      pairedModule = saved.getString("module", ""); pairedToken = saved.getString("token", "");
    }
    saved.end();
  }
  if (!strlen(HAVEN_WIFI_SSID) || !strlen(HAVEN_ROOT_CA) || strncmp(HAVEN_EXCHANGE_URL, "https://", 8)) {
    Diag.println("[WIFI] Configure secrets.h before network use"); return;
  }
  if (xTaskCreatePinnedToCore(wifiTask, "haven_wifi", 24576, nullptr, 1, nullptr, 1) != pdPASS)
    Diag.println("[ERROR] Wi-Fi task allocation failed");
}
