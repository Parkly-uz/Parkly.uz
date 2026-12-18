// =====================================================================
//  PARKLY.UZ — ESP32-CAM GATE (entry / exit) CONFIG
//  One sketch, two roles: set GATE_ROLE, flash one board per gate.
// =====================================================================
#pragma once

#include <esp_camera.h>
#if __has_include("secrets.h")
  #include "secrets.h"        // optional, gitignored: WIFI_SSID, WIFI_PASS, DEVICE_TOKEN
#endif
#ifndef WIFI_SSID
  #define WIFI_SSID         "Parkly_IoT_Network"
#endif
#ifndef WIFI_PASS
  #define WIFI_PASS         "SecureParkingPassword2026"
#endif
#ifndef DEVICE_TOKEN
  #define DEVICE_TOKEN      ""
#endif
// 0 = no auth (development). 1 = require X-Device-Token on /open, /api/entry, backend calls.
#define AUTH_ENABLED        0

// ---------------- Role: flash entry board and exit board separately ----------------
#define ROLE_ENTRY 1
#define ROLE_EXIT  2
#define GATE_ROLE  ROLE_ENTRY

#if GATE_ROLE == ROLE_ENTRY
  #define GATE_ID        "entry"
  #define GATE_PATH      "/api/v1/gate/entry"
  #define IP_CAM         192, 168, 4, 20
  #define GATE_FALLBACK_TO_HUB 1   // entry: ask hub if backend is unreachable
#else
  #define GATE_ID        "exit"
  #define GATE_PATH      "/api/v1/gate/exit"
  #define IP_CAM         192, 168, 4, 21
  #define GATE_FALLBACK_TO_HUB 0   // exit: stay closed if backend is unreachable
#endif

// ---------------- Network (hub SoftAP 192.168.4.x) ----------------
#define WIFI_RETRY_MS       5000
#define IP_GATEWAY          192, 168, 4, 1     // ESP8266 hub (SoftAP)
#define IP_SUBNET           255, 255, 255, 0
#define HUB_URL             "http://192.168.4.1"
// Backend host must join the same hotspot. Give it a fixed IP / DHCP reservation.
#define BACKEND_URL         "http://192.168.4.2:8000"
#define BACKEND_TIMEOUT_MS  2500     // image POST + decision
#define HUB_TIMEOUT_MS      1500
#define HEARTBEAT_MS        5000
#define ASK_RETRY_MS        4000     // re-ask while car waits and network failed
#define TOKEN_HEADER        "X-Device-Token"

// ---------------- Pins (AI-Thinker) ----------------
#define CAM_ENTRY_IR        13       // IR beam sensor
#define IR_ACTIVE_LOW       true
#define CAM_FLASH_LED       4        // kept off
#define GATE_IR_DEBOUNCE_MS 150
// NOTE: GPIO12 is a boot-strapping pin. If the board fails to boot with the servo
// connected, move the servo to GPIO14 and change this define.
#define CAM_ENTRY_SERVO     12

// ---------------- Servo / barrier ----------------
#define SERVO_MIN_US        500
#define SERVO_MAX_US        2400
#define SERVO_CLOSED_DEG    0
#define SERVO_OPEN_DEG      90
#define GATE_CLOSE_DELAY_MS 2500
#define GATE_MAX_OPEN_MS    15000
#define GATE_MANUAL_OPEN_MS 5000
#define SERVO_DETACH_MS     3000

// ---------------- Camera ----------------
#define CAM_FRAME_SIZE_PSRAM FRAMESIZE_SVGA   // 800x600: better plate detail
#define CAM_FRAME_SIZE_DRAM  FRAMESIZE_VGA    // fallback without PSRAM
#define CAM_JPEG_QUALITY     10               // lower = better quality
