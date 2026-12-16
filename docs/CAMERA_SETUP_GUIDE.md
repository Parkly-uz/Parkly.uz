# ESP32-CAM Gate Setup & Plate Test Guide

Step-by-step: flash the entry/exit cameras, flash the hub, and test plate reading from a laptop.

> **Status:** the firmware in this branch has **not been compiled or tested on hardware** yet.
> Follow the steps and report compile errors or serial logs. Auth is **disabled** for now (`AUTH_ENABLED 0`).

## 0. What you need
- 2 × ESP32-CAM (AI-Thinker, with OV2640) — one for **entry**, one for **exit**
- 1 × ESP8266 NodeMCU v2 (hub) with OLED SSD1306 (optional)
- 2 × FTDI USB-to-serial adapter (3.3 V logic) or ESP32-CAM-MB programmer base
- IR obstacle sensors (one per gate), servo motors (SG90), jumper wires
- Stable 5 V supply, **≥1 A** per cam (weak USB power causes brownouts and failed captures)
- Laptop with Arduino IDE 2.x and Python 3.12 (`uv` installed)

## 1. Network layout
The hub creates the hotspot; everything joins it.

| Device | IP | Notes |
|---|---|---|
| ESP8266 hub (SoftAP) | `192.168.4.1` | SSID `Parkly_IoT_Network`, web page at `http://192.168.4.1` |
| Entry ESP32-CAM | `192.168.4.20` | `GATE_ROLE ROLE_ENTRY` |
| Exit ESP32-CAM | `192.168.4.21` | `GATE_ROLE ROLE_EXIT` |
| Laptop / backend | `192.168.4.2` | join the hotspot; set this IP manually if DHCP gives another |

## 2. Wiring (each ESP32-CAM)
| Part | ESP32-CAM pin |
|---|---|
| IR sensor OUT | GPIO13 |
| Servo signal | GPIO12 |
| Servo / IR power | 5 V and GND (not the 3.3 V pin) |

GPIO12 is a boot-strapping pin. If the board won't boot with the servo connected, move the servo to **GPIO14** and change `CAM_ENTRY_SERVO` in `esp32_cam_gate/config.h`.

## 3. Install Arduino IDE support
1. Arduino IDE → **Settings → Additional boards manager URLs**, add:
   - `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
   - `http://arduino.esp8266.com/stable/package_esp8266com_index.json`
2. **Boards Manager**: install **esp32 by Espressif** and **esp8266 by ESP8266 Community**.
3. **Library Manager**: install `ESP32Servo`, `ArduinoJson` (v7), `Adafruit SSD1306`, `Adafruit GFX Library`.
4. ESP8266 hub also needs `ESPAsyncTCP` and `ESPAsyncWebServer` (not in Library Manager): download both as ZIP from GitHub (`me-no-dev/ESPAsyncTCP`, `me-no-dev/ESPAsyncWebServer`) → **Sketch → Include Library → Add .ZIP Library**.

## 4. Flash the hub first (ESP8266 NodeMCU)
1. Open `esp32_firmware/esp8266_center_hub/esp8266_center_hub.ino`.
2. **Tools → Board → ESP8266 Boards → NodeMCU 1.0 (ESP-12E Module)**, pick the USB port.
3. In `config.h`: keep `HUB_EXIT_GATE 1` until the exit cam is working, then set it to `0`.
4. Click **Upload**. Open Serial Monitor at **115200**; expect `SoftAP ok`.
5. On your laptop/phone join Wi-Fi `Parkly_IoT_Network` and open `http://192.168.4.1`.

## 5. Flash the cameras (ESP32-CAM, AI-Thinker)
Do this twice: once as entry, once as exit.

1. Open `esp32_firmware/esp32_cam_gate/esp32_cam_gate.ino`.
2. In `config.h` set the role:
   - entry board: `#define GATE_ROLE  ROLE_ENTRY`
   - exit board: `#define GATE_ROLE  ROLE_EXIT`
3. Set `BACKEND_URL` to your laptop's IP on the hotspot (default `http://192.168.4.2:8000`). It is not needed for the camera test in section 7.
4. **Tools → Board → esp32 → AI Thinker ESP32-CAM**. Partition scheme: **Huge APP (3MB No OTA)**.
5. FTDI wiring for flashing:

   | FTDI | ESP32-CAM |
   |---|---|
   | 5V | 5V |
   | GND | GND |
   | TX | U0R |
   | RX | U0T |
   | — | **GPIO0 → GND** (flash mode) |

6. Press the board's **RST** button, click **Upload**. If it hangs at `Connecting...`, press RST again.
7. When upload finishes: **remove the GPIO0–GND jumper**, press RST.
8. Serial Monitor at 115200 should show `[CAM] PARKLY.UZ GATE: entry`, `kamera ok`, then `Wi-Fi ulandi`.
9. Check from a browser on the hotspot: `http://192.168.4.20/status` (JSON) and `http://192.168.4.20/capture` (a photo).
10. Repeat for the exit board with `ROLE_EXIT`; check `http://192.168.4.21/status`.

Focus: twist the lens ring until a plate at gate distance is sharp. Mount the cam so the plate is ≥ about 100 px wide, and avoid headlights pointing into the lens.

## 6. Troubleshooting (firmware)
| Symptom | Fix |
|---|---|
| `Connecting......` forever | GPIO0 not grounded, or TX/RX swapped; press RST during connect |
| Brownout / reboot loop | Use a 5 V ≥1 A supply, shorter USB cable |
| `kamera XATO 0x...` | Re-seat the camera ribbon cable; power-cycle |
| Boots only without the servo | Move servo to GPIO14 (see section 2) |
| Cam never gets IP `.20` | Hub not running, or SSID/password differ between `config.h` files |
| Compile error `secrets.h` | It is optional — only used if the file exists |
| Hub: `/api/entry` always 401 | Keep `AUTH_ENABLED 0`; some ESPAsyncWebServer forks hide custom headers |

## 7. Test cameras and plate reading from the laptop
One-time setup (from the repo root):
```bash
uv venv --python 3.12 .venv-cam
uv pip install --python .venv-cam/bin/python -r tools/requirements-cam-test.txt
```
The first plate read downloads EasyOCR models (about 1–2 minutes, needs internet; run it once before going to the gate).

Join the `Parkly_IoT_Network` hotspot, then:
```bash
# Live windows for entry + exit with plate overlay (SPACE = read now, S = save, Q = quit)
.venv-cam/bin/python tools/cam_live_view.py

# Terminal: grab one frame from each camera, print plates, save JPEGs to tools/captures/
.venv-cam/bin/python tools/cam_plate_test.py
.venv-cam/bin/python tools/cam_plate_test.py --watch 2        # repeat every 2 s

# Custom camera IPs
.venv-cam/bin/python tools/cam_plate_test.py --entry http://192.168.4.20 --exit http://192.168.4.21

# OCR a photo with no camera
.venv-cam/bin/python tools/cam_plate_test.py --file photo.jpg
```
Expected output:
```
[entry] frame ok (800x600, 41 KB, 180 ms)
[entry] PLATE 01 A 777 AA  type=INDIVIDUAL  ocr_conf=0.93  via=clahe2x  (2900 ms)
```
- `FAIL: cannot reach ...` → laptop not on the hotspot, wrong IP, or the cam is off. Check `/status` in a browser.
- `no valid plate found` → check the saved image in `tools/captures/` (focus, angle, glare, plate size).
- OCR takes about 3 s per frame on CPU; that is fine for testing.

## 8. What is not done yet
- The backend gate endpoints (`/api/v1/gate/entry|exit|confirm`) do not exist yet, so entry falls back to the hub and exit stays closed.
- No database or admin-panel records yet.
- Auth is off. Set `AUTH_ENABLED 1` and create `secrets.h` (copy `secrets.h.example`) when you are ready.
- The Wi-Fi password in `config.h` defaults was committed earlier; change it before any real deployment.
