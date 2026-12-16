// =====================================================================
//  PARKLY.UZ — GATE (ESP32-CAM AI-Thinker), entry or exit by GATE_ROLE
//  IR trips -> JPEG POST to backend (ANPR) -> allow/deny -> servo barrier.
//  Camera stream (port 81) + control (port 80).
// =====================================================================
#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <esp_camera.h>
#include <esp_http_server.h>
#include <ESP32Servo.h>
#include "config.h"

// ---------------- AI-Thinker kamera pinlari ----------------
#define PWDN_GPIO_NUM   32
#define RESET_GPIO_NUM  -1
#define XCLK_GPIO_NUM    0
#define SIOD_GPIO_NUM   26
#define SIOC_GPIO_NUM   27
#define Y9_GPIO_NUM     35
#define Y8_GPIO_NUM     34
#define Y7_GPIO_NUM     39
#define Y6_GPIO_NUM     36
#define Y5_GPIO_NUM     21
#define Y4_GPIO_NUM     19
#define Y3_GPIO_NUM     18
#define Y2_GPIO_NUM      5
#define VSYNC_GPIO_NUM  25
#define HREF_GPIO_NUM   23
#define PCLK_GPIO_NUM   22

static bool camOk = false;
static httpd_handle_t ctrlHttpd = nullptr, streamHttpd = nullptr;

// httpd task'lari va loop() o'rtasidagi umumiy holat
static volatile bool reqManualOpen = false;
static volatile bool gateIsOpen = false, irNow = false;
static volatile int servoAngle = SERVO_CLOSED_DEG;

// ---------------- Shlagbaum ----------------
static Servo servo;
static bool servoAttached = false;
static uint32_t openedAt = 0, lastIr = 0, holdUntil = 0, movedAt = 0;
static bool entryArmed = true;
static bool irStable = false, irLast = false;
static uint32_t irSince = 0;
static bool needHeartbeat = true;
static uint32_t lastHb = 0, lastWifiTry = 0;
static bool wasConnected = false;
static bool retryPending = false;
static uint32_t retryAt = 0;
static bool confirmPending = false, confirmPassed = false;
static char lastPlate[16] = "";
enum Decision { D_ALLOW, D_DENY, D_NETFAIL };

static bool readIr() {
  return digitalRead(CAM_ENTRY_IR) == (IR_ACTIVE_LOW ? LOW : HIGH);
}

static void servoMove(int angle) {
  if (!servoAttached) { servo.attach(CAM_ENTRY_SERVO, SERVO_MIN_US, SERVO_MAX_US); servoAttached = true; }
  servo.write(angle);
  servoAngle = angle;
  movedAt = millis();
  needHeartbeat = true;
}

static void gateOpen(uint32_t minHold) {
  uint32_t now = millis();
  openedAt = now;
  lastIr = now;
  holdUntil = now + minHold;
  if (!gateIsOpen) {
    gateIsOpen = true;
    servoMove(SERVO_OPEN_DEG);
    Serial.println(F("[CAM] shlagbaum OCHILDI"));
  }
}

static void gateUpdate(bool ir) {
  uint32_t now = millis();
  if (gateIsOpen) {
    if (ir) lastIr = now;
    bool cleared = !ir && now - lastIr >= GATE_CLOSE_DELAY_MS && (int32_t)(now - holdUntil) >= 0;
    bool timeout = now - openedAt >= GATE_MAX_OPEN_MS;
    if (cleared || timeout) {
      gateIsOpen = false;
      servoMove(SERVO_CLOSED_DEG);
      confirmPending = true;
      confirmPassed = !timeout;     // car cleared the beam vs. timed out under it
      Serial.printf("[CAM] shlagbaum YOPILDI%s\n", timeout ? " (15s limit)" : "");
    }
  }
  if (SERVO_DETACH_MS > 0 && servoAttached && now - movedAt >= SERVO_DETACH_MS) {
    servo.detach();
    servoAttached = false;
  }
}

// ---------------- Kamera ----------------
static bool cameraInit() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;   // kamera XCLK: timer 0 / channel 0
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM; c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM; c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = CAM_FRAME_SIZE_DRAM;
  c.jpeg_quality = CAM_JPEG_QUALITY;
  c.grab_mode = CAMERA_GRAB_LATEST;
  if (psramFound()) {
    c.frame_size = CAM_FRAME_SIZE_PSRAM;
    c.fb_count = 2;
    c.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    c.fb_count = 1;
    c.fb_location = CAMERA_FB_IN_DRAM;
    c.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
  }
  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("[CAM] kamera XATO 0x%x\n", err);
    return false;
  }
  Serial.printf("[CAM] kamera ok (PSRAM: %s)\n", psramFound() ? "bor" : "yo'q");
  return true;
}

// ---------------- HTTP handler'lar ----------------
#define PART_BOUNDARY "cs123frame"
static const char* STREAM_TYPE = "multipart/x-mixed-replace;boundary=" PART_BOUNDARY;
static const char* STREAM_BOUNDARY = "\r\n--" PART_BOUNDARY "\r\n";
static const char* STREAM_PART = "Content-Type: image/jpeg\r\nContent-Length: %u\r\n\r\n";

// Bloklovchi: alohida httpd (port 81) task'ida ishlaydi, loop() ga ta'sir qilmaydi
static esp_err_t streamHandler(httpd_req_t* req) {
  if (!camOk) { httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "camera"); return ESP_FAIL; }
  esp_err_t res = httpd_resp_set_type(req, STREAM_TYPE);
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  Serial.println(F("[CAM] stream boshlandi"));
  char part[64];
  while (res == ESP_OK) {
    camera_fb_t* fb = esp_camera_fb_get();
    if (!fb) { res = ESP_FAIL; break; }
    size_t hlen = snprintf(part, sizeof(part), STREAM_PART, fb->len);
    res = httpd_resp_send_chunk(req, STREAM_BOUNDARY, strlen(STREAM_BOUNDARY));
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, part, hlen);
    if (res == ESP_OK) res = httpd_resp_send_chunk(req, (const char*)fb->buf, fb->len);
    esp_camera_fb_return(fb);
  }
  Serial.println(F("[CAM] stream tugadi"));
  return res;
}

static esp_err_t captureHandler(httpd_req_t* req) {
  if (!camOk) { httpd_resp_send_err(req, HTTPD_500_INTERNAL_SERVER_ERROR, "camera"); return ESP_FAIL; }
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) { httpd_resp_send_500(req); return ESP_FAIL; }
  httpd_resp_set_type(req, "image/jpeg");
  httpd_resp_set_hdr(req, "Content-Disposition", "inline; filename=capture.jpg");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  esp_err_t res = httpd_resp_send(req, (const char*)fb->buf, fb->len);
  esp_camera_fb_return(fb);
  return res;
}

static bool tokenOk(httpd_req_t* req) {
  if (!AUTH_ENABLED) return true;
  size_t n = httpd_req_get_hdr_value_len(req, TOKEN_HEADER);
  if (n == 0 || n > 80) return false;
  char buf[96];
  if (httpd_req_get_hdr_value_str(req, TOKEN_HEADER, buf, sizeof(buf)) != ESP_OK) return false;
  return strcmp(buf, DEVICE_TOKEN) == 0;
}

// POST /open with X-Device-Token. No CORS header: browsers on other sites can't call it.
static esp_err_t openHandler(httpd_req_t* req) {
  httpd_resp_set_type(req, "application/json");
  if (!tokenOk(req)) {
    httpd_resp_set_status(req, "401 Unauthorized");
    return httpd_resp_sendstr(req, "{\"ok\":false}");
  }
  reqManualOpen = true;   // servo moves in loop()
  return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t statusHandler(httpd_req_t* req) {
  char buf[200];
  snprintf(buf, sizeof(buf),
           "{\"cam\":%s,\"psram\":%s,\"ir\":%d,\"gate\":%d,\"servo\":%d,\"rssi\":%d,\"up\":%lu,\"heap\":%u}",
           camOk ? "true" : "false", psramFound() ? "true" : "false", irNow ? 1 : 0, gateIsOpen ? 1 : 0,
           servoAngle, WiFi.RSSI(), (unsigned long)(millis() / 1000), ESP.getFreeHeap());
  httpd_resp_set_type(req, "application/json");
  httpd_resp_set_hdr(req, "Access-Control-Allow-Origin", "*");
  return httpd_resp_sendstr(req, buf);
}

static void startServers() {
  httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
  cfg.server_port = 80;
  cfg.ctrl_port = 32768;
  cfg.lru_purge_enable = true;
  if (httpd_start(&ctrlHttpd, &cfg) == ESP_OK) {
    httpd_uri_t cap = {"/capture", HTTP_GET, captureHandler, nullptr};
    httpd_uri_t opp = {"/open", HTTP_POST, openHandler, nullptr};
    httpd_uri_t st = {"/status", HTTP_GET, statusHandler, nullptr};
    httpd_register_uri_handler(ctrlHttpd, &cap);
    httpd_register_uri_handler(ctrlHttpd, &opp);
    httpd_register_uri_handler(ctrlHttpd, &st);
    Serial.println(F("[CAM] port 80: /capture /open /status"));
  }
  cfg.server_port = 81;
  cfg.ctrl_port = 32769;
  if (httpd_start(&streamHttpd, &cfg) == ESP_OK) {
    httpd_uri_t str = {"/stream", HTTP_GET, streamHandler, nullptr};
    httpd_register_uri_handler(streamHttpd, &str);
    Serial.println(F("[CAM] port 81: /stream"));
  }
}

// ---------------- Backend / hub communication (loop() only) ----------------
// Tiny JSON helpers (no ArduinoJson dependency on the cam).
static bool jsonTrue(const String& b, const char* key) {
  int k = b.indexOf(String("\"") + key + "\"");
  if (k < 0) return false;
  int c = b.indexOf(':', k);
  if (c < 0) return false;
  c++;
  while (c < (int)b.length() && b[c] == ' ') c++;
  return b.startsWith("true", c);
}

static void jsonStr(const String& b, const char* key, char* out, size_t n) {
  out[0] = 0;
  int k = b.indexOf(String("\"") + key + "\"");
  if (k < 0) return;
  int q1 = b.indexOf('"', b.indexOf(':', k) + 1);
  if (q1 < 0) return;
  int q2 = b.indexOf('"', q1 + 1);
  if (q2 < 0) return;
  size_t i = 0;
  for (int j = q1 + 1; j < q2 && i < n - 1; j++) {
    char ch = b[j];
    if (isalnum((unsigned char)ch)) out[i++] = ch;   // plates: A-Z 0-9 only
  }
  out[i] = 0;
}

static void sendHeartbeat() {
  char url[160];
  snprintf(url, sizeof(url), HUB_URL "/api/cam?ir=%d&servo=%d&gate=%d&rssi=%d&up=%lu&heap=%u",
           irStable ? 1 : 0, (int)servoAngle, gateIsOpen ? 1 : 0, WiFi.RSSI(),
           (unsigned long)(millis() / 1000), ESP.getFreeHeap());
  HTTPClient http;
  http.setTimeout(HUB_TIMEOUT_MS);
  http.setConnectTimeout(HUB_TIMEOUT_MS);
  if (!http.begin(url)) return;
  int code = http.GET();
  http.end();
  if (code != 200) Serial.printf("[CAM] heartbeat XATO (%d)\n", code);
}

// Grab a fresh frame: discard one buffered frame so exposure/content is current.
static camera_fb_t* grabFrame() {
  camera_fb_t* old = esp_camera_fb_get();
  if (old) esp_camera_fb_return(old);
  return esp_camera_fb_get();
}

// Send JPEG to backend (ANPR + rules). Returns allow/deny, or NETFAIL if unreachable.
static Decision askBackend() {
  if (!camOk) return D_NETFAIL;
  camera_fb_t* fb = grabFrame();
  if (!fb) { Serial.println(F("[CAM] kadr olinmadi")); return D_NETFAIL; }

  HTTPClient http;
  http.setTimeout(BACKEND_TIMEOUT_MS);
  http.setConnectTimeout(BACKEND_TIMEOUT_MS);
  Decision d = D_NETFAIL;
  if (http.begin(BACKEND_URL GATE_PATH "?gate_id=" GATE_ID)) {
    http.addHeader("Content-Type", "image/jpeg");
    if (AUTH_ENABLED) http.addHeader(TOKEN_HEADER, DEVICE_TOKEN);
    int code = http.POST(fb->buf, fb->len);
    if (code == 200) {
      String body = http.getString();
      jsonStr(body, "plate", lastPlate, sizeof(lastPlate));
      d = jsonTrue(body, "allow") ? D_ALLOW : D_DENY;
      Serial.printf("[CAM] backend: %s plate=%s\n", d == D_ALLOW ? "ALLOW" : "DENY", lastPlate);
    } else if (code >= 400 && code < 500) {
      d = D_DENY;   // rejected (bad token, blacklisted, ...): do not fall back
      Serial.printf("[CAM] backend rad etdi (%d)\n", code);
    } else {
      Serial.printf("[CAM] backend XATO (%d)\n", code);
    }
    http.end();
  }
  esp_camera_fb_return(fb);
  return d;
}

#if GATE_FALLBACK_TO_HUB
// Offline fallback: hub decides by free-slot count only (no plate).
static Decision askHub() {
  HTTPClient http;
  http.setTimeout(HUB_TIMEOUT_MS);
  http.setConnectTimeout(HUB_TIMEOUT_MS);
  if (!http.begin(HUB_URL "/api/entry")) return D_NETFAIL;
  if (AUTH_ENABLED) http.addHeader(TOKEN_HEADER, DEVICE_TOKEN);
  int code = http.POST("");
  Decision d = D_NETFAIL;
  if (code == 200) d = jsonTrue(http.getString(), "allow") ? D_ALLOW : D_DENY;
  http.end();
  Serial.printf("[CAM] hub fallback: %d\n", (int)d);
  return d;
}
#endif

static void requestGate() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println(F("[CAM] Wi-Fi yo'q -> OCHILMAYDI"));
    retryPending = true; retryAt = millis() + ASK_RETRY_MS;
    return;
  }
  lastPlate[0] = 0;
  Decision d = askBackend();
#if GATE_FALLBACK_TO_HUB
  if (d == D_NETFAIL) d = askHub();
#endif
  if (d == D_ALLOW) gateOpen(0);
  else if (d == D_NETFAIL) { retryPending = true; retryAt = millis() + ASK_RETRY_MS; Serial.println(F("[CAM] aloqa yo'q -> qayta uriniladi")); }
  else Serial.println(F("[CAM] RAD ETILDI -> ochilmaydi"));
}

// Tell backend whether the car actually passed (closes session / audit trail). Best effort.
static void sendConfirm() {
  confirmPending = false;
  if (WiFi.status() != WL_CONNECTED) return;
  char url[160];
  snprintf(url, sizeof(url), BACKEND_URL "/api/v1/gate/confirm?gate_id=" GATE_ID "&passed=%d&plate=%s",
           confirmPassed ? 1 : 0, lastPlate);
  HTTPClient http;
  http.setTimeout(HUB_TIMEOUT_MS);
  http.setConnectTimeout(HUB_TIMEOUT_MS);
  if (!http.begin(url)) return;
  if (AUTH_ENABLED) http.addHeader(TOKEN_HEADER, DEVICE_TOKEN);
  int code = http.POST("");
  http.end();
  if (code != 200) Serial.printf("[CAM] confirm XATO (%d)\n", code);
}

static void wifiBegin() {
  WiFi.config(IPAddress(IP_CAM), IPAddress(IP_GATEWAY), IPAddress(IP_SUBNET), IPAddress(IP_GATEWAY));
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

static void wifiTick(uint32_t now) {
  bool ok = WiFi.status() == WL_CONNECTED;
  if (ok != wasConnected) {
    wasConnected = ok;
    if (ok) {
      Serial.printf("[CAM] Wi-Fi ulandi, IP=%s RSSI=%d\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
      needHeartbeat = true;
    } else {
      Serial.println(F("[CAM] Wi-Fi uzildi"));
    }
  }
  if (!ok && now - lastWifiTry >= WIFI_RETRY_MS) {
    lastWifiTry = now;
    Serial.println(F("[CAM] Wi-Fi qayta ulanish..."));
    WiFi.disconnect();
    wifiBegin();
  }
}

void setup() {
  pinMode(CAM_FLASH_LED, OUTPUT);
  digitalWrite(CAM_FLASH_LED, LOW);   // flash LED doim o'chiq
  Serial.begin(115200);
  delay(100);
  Serial.println(F("\n[CAM] PARKLY.UZ GATE: " GATE_ID));

  pinMode(CAM_ENTRY_IR, INPUT_PULLUP);
  camOk = cameraInit();
  digitalWrite(CAM_FLASH_LED, LOW);

  // Kamera LEDC timer 0 ni ishlatadi — servo uchun 1..3 timerlar ajratiladi
  ESP32PWM::allocateTimer(1);
  ESP32PWM::allocateTimer(2);
  ESP32PWM::allocateTimer(3);
  servo.setPeriodHertz(50);
  servoMove(SERVO_CLOSED_DEG);

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);            // stream barqaror bo'lishi uchun
  WiFi.setAutoReconnect(false);    // qayta ulanishni o'zimiz boshqaramiz (har 5 s)
  wifiBegin();
  lastWifiTry = millis();

  startServers();
}

void loop() {
  uint32_t now = millis();

  bool v = readIr();
  irNow = v;
  if (v != irLast) { irLast = v; irSince = now; }
  else if (v != irStable && now - irSince >= GATE_IR_DEBOUNCE_MS) {
    irStable = v;
    needHeartbeat = true;
    Serial.printf("[CAM] kirish IR -> %s\n", v ? "MASHINA" : "bo'sh");
  }

  if (!irStable) { entryArmed = true; retryPending = false; }
  if (irStable && entryArmed && !gateIsOpen) {
    entryArmed = false;   // one decision per car; network failures retry below
    requestGate();
  }
  if (retryPending && irStable && !gateIsOpen && (int32_t)(now - retryAt) >= 0) {
    retryPending = false;
    requestGate();
  }
  if (reqManualOpen) {
    reqManualOpen = false;
    Serial.println(F("[CAM] qo'lda ochish (5 s)"));
    gateOpen(GATE_MANUAL_OPEN_MS);
  }
  gateUpdate(irStable);
  if (confirmPending && !gateIsOpen) sendConfirm();

  wifiTick(now);
  if (WiFi.status() == WL_CONNECTED && (needHeartbeat || now - lastHb >= HEARTBEAT_MS)) {
    needHeartbeat = false;
    lastHb = now;
    sendHeartbeat();
  }
}
