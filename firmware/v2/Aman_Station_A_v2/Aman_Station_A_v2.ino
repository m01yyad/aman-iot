/*
 * AMAN - receiver station firmware, version 2 (OPTIONAL).
 *
 * The original Aman_Station_A.ino works with the AMAN dashboard unchanged.
 * This version keeps exactly the same human-readable output and adds:
 *   1. A heartbeat line every 5 s:
 *        AMAN_HB station=Station_A fw=2 uptime=123 scans=45 det=30 fails=0
 *      The dashboard identifies the station from it without restarting the
 *      board, and can tell "station alive, child not seen" from "station silent".
 *   2. Scan-failure recovery: if BLE scans keep returning immediately
 *      (the "fast scan loop" seen during testing), the board reinitialises
 *      BLE, and restarts itself if that does not help.
 *   3. One detection block per advertising packet as before, but at most one
 *      block per device per scan (active scanning can report the advertisement
 *      and the scan response separately).
 *
 * Station_B: use Aman_Station_B_v2.ino (identical except STATION_NAME).
 * Compiled for ESP32 Dev Module with Arduino-ESP32 core 3.3.12. Not yet uploaded
 * or tested on the boards.
 */

#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

#define STATION_NAME "Station_A"
#define BOOT_BANNER "AMAN - Station A Starting"
#define TARGET_NAME "AMAN_CHILD_001"
#define SERVICE_UUID "12345678-1234-1234-1234-123456789abc"

static const uint32_t SCAN_SECONDS = 2;
static const uint32_t LOOP_DELAY_MS = 500;
static const uint32_t HEARTBEAT_MS = 5000;
// A 2 s scan that returns in under 300 ms did not actually scan.
static const uint32_t MIN_SCAN_MS = 300;
static const uint8_t FAILS_BEFORE_REINIT = 5;
static const uint8_t FAILS_BEFORE_RESTART = 15;

BLEScan* scanner = nullptr;
volatile bool childDetected = false;
volatile bool reportedThisScan = false;

uint32_t scans = 0;
uint32_t detections = 0;
uint32_t scanFailures = 0;
uint8_t consecutiveFails = 0;
uint32_t lastHeartbeat = 0;

class ScanCallbacks : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice device) override {
    bool nameMatch = device.haveName() && String(device.getName().c_str()) == TARGET_NAME;
    bool uuidMatch = device.isAdvertisingService(BLEUUID(SERVICE_UUID));
    if (!(nameMatch || uuidMatch) || reportedThisScan) return;

    childDetected = true;
    reportedThisScan = true;
    detections++;

    Serial.println("==============================");
    Serial.println("CHILD DETECTED");
    Serial.print("Station: ");
    Serial.println(STATION_NAME);
    Serial.print("Child ID: ");
    Serial.println(TARGET_NAME);
    Serial.print("MAC: ");
    Serial.println(device.getAddress().toString().c_str());
    Serial.print("RSSI: ");
    Serial.print(device.getRSSI());
    Serial.println(" dBm");
    Serial.println("==============================");
  }
};

void setupScanner() {
  BLEDevice::init("");
  scanner = BLEDevice::getScan();
  scanner->setAdvertisedDeviceCallbacks(new ScanCallbacks());
  scanner->setActiveScan(true);
  scanner->setInterval(100);
  scanner->setWindow(95);
}

void heartbeat() {
  Serial.print("AMAN_HB station=");
  Serial.print(STATION_NAME);
  Serial.print(" fw=2 uptime=");
  Serial.print(millis() / 1000);
  Serial.print(" scans=");
  Serial.print(scans);
  Serial.print(" det=");
  Serial.print(detections);
  Serial.print(" fails=");
  Serial.println(scanFailures);
}

void setup() {
  Serial.begin(115200);
  delay(50);
  Serial.println(BOOT_BANNER);
  setupScanner();
  heartbeat();
  lastHeartbeat = millis();
}

void loop() {
  childDetected = false;
  reportedThisScan = false;

  Serial.println("Scanning for child...");
  uint32_t t0 = millis();
  scanner->start(SCAN_SECONDS, false);
  uint32_t elapsed = millis() - t0;
  scans++;

  if (!childDetected) {
    Serial.println("Child NOT detected in this scan");
  }
  scanner->clearResults();

  // ---- scan-failure recovery -------------------------------------------
  if (elapsed < MIN_SCAN_MS) {
    scanFailures++;
    consecutiveFails++;
    if (consecutiveFails == FAILS_BEFORE_REINIT) {
      Serial.println("AMAN_WARN station=" STATION_NAME " msg=scan_failing_reinit_ble");
      BLEDevice::deinit(false);
      delay(200);
      setupScanner();
    } else if (consecutiveFails >= FAILS_BEFORE_RESTART) {
      Serial.println("AMAN_WARN station=" STATION_NAME " msg=scan_failing_restart");
      delay(100);
      ESP.restart();
    }
    delay(LOOP_DELAY_MS);  // also prevents flooding the serial port
  } else {
    consecutiveFails = 0;
  }

  if (millis() - lastHeartbeat >= HEARTBEAT_MS) {
    heartbeat();
    lastHeartbeat = millis();
  }

  delay(LOOP_DELAY_MS);
}
