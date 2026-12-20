/*
 * AMAN - receiver station firmware, version 3 (fast sampling).
 *
 * Why: the original sketch runs a 2 s scan + 500 ms delay and the BLE library
 * reports each device only once per scan, so the dashboard gets at most one
 * RSSI reading every ~2.5 s per station. That is too slow for stable tracking.
 *
 * What v3 does:
 *   - scans continuously (interval 100 ms, window 95 ms) with duplicate
 *     reports enabled, so every advertisement of the child beacon is
 *     received (the beacon advertises every 100-200 ms);
 *   - collects the RSSI of every packet in a REPORT_MS (400 ms) window and
 *     prints ONE aggregated reading per window: the median of the samples;
 *   - prints exactly the same text block as the original firmware, so the
 *     AMAN backend parser needs no change:
 *
 *       Scanning for child...
 *       ==============================
 *       CHILD DETECTED
 *       Station: Station_C
 *       Child ID: AMAN_CHILD_001
 *       MAC: d4:e9:f4:b4:d8:96
 *       RSSI: -64 dBm
 *       ==============================
 *
 *     or "Child NOT detected in this scan" for a window without packets;
 *   - a heartbeat every 5 s (same format as v2):
 *       AMAN_HB station=Station_C fw=3 uptime=123 windows=300 samples=1500 rate=6.1
 *     where rate = packets per second received from the beacon.
 *
 * Station B / C: use Aman_Station_B_v3.ino / Aman_Station_C_v3.ino
 * (identical except STATION_NAME and BOOT_BANNER).
 * Board: ESP32 Dev Module, Arduino-ESP32 core 3.x, default partition scheme.
 */

#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

#define STATION_NAME "Station_C"
#define BOOT_BANNER "AMAN - Station C Starting"
#define TARGET_NAME "AMAN_CHILD_001"
#define SERVICE_UUID "12345678-1234-1234-1234-123456789abc"

static const uint32_t REPORT_MS = 400;     // one aggregated reading per window (250-500 ms)
static const uint32_t HEARTBEAT_MS = 5000;
static const uint32_t SCAN_CHUNK_S = 30;   // scan is restarted every 30 s (and if it ever stops)
static const uint8_t MAX_SAMPLES = 32;     // per window; the beacon sends ~2-8 packets per window

BLEScan* scanner = nullptr;
BLEUUID targetUuid(SERVICE_UUID);

portMUX_TYPE sampleLock = portMUX_INITIALIZER_UNLOCKED;
int8_t samples[MAX_SAMPLES];
volatile uint8_t sampleCount = 0;
char childMac[18] = "";
volatile bool scanRunning = false;

uint32_t windowStart = 0;
uint32_t lastHeartbeat = 0;
uint32_t windows = 0;
uint32_t totalSamples = 0;
uint32_t samplesSinceHeartbeat = 0;

class ScanCallbacks : public BLEAdvertisedDeviceCallbacks {
  void onResult(BLEAdvertisedDevice device) override {
    bool nameMatch = device.haveName() && device.getName() == TARGET_NAME;
    bool uuidMatch = device.haveServiceUUID() && device.isAdvertisingService(targetUuid);
    if (!(nameMatch || uuidMatch)) return;
    int rssi = device.getRSSI();
    if (rssi >= 0 || rssi < -120) return;
    portENTER_CRITICAL(&sampleLock);
    if (sampleCount < MAX_SAMPLES) samples[sampleCount++] = (int8_t)rssi;
    if (childMac[0] == '\0') {
      strncpy(childMac, device.getAddress().toString().c_str(), sizeof(childMac) - 1);
    }
    portEXIT_CRITICAL(&sampleLock);
  }
};

void onScanEnd(BLEScanResults results) {
  scanRunning = false;
}

void startScan() {
  scanner->clearResults();
  scanRunning = scanner->start(SCAN_CHUNK_S, onScanEnd, false);
}

int medianOf(int8_t* v, uint8_t n) {
  // insertion sort: n <= 32
  for (uint8_t i = 1; i < n; i++) {
    int8_t key = v[i];
    int8_t j = i - 1;
    while (j >= 0 && v[j] > key) {
      v[j + 1] = v[j];
      j--;
    }
    v[j + 1] = key;
  }
  if (n % 2) return v[n / 2];
  return (v[n / 2 - 1] + v[n / 2]) / 2;  // integer dBm, like the original firmware
}

void report() {
  int8_t local[MAX_SAMPLES];
  uint8_t n;
  char mac[18];
  portENTER_CRITICAL(&sampleLock);
  n = sampleCount;
  memcpy(local, samples, n);
  sampleCount = 0;
  memcpy(mac, childMac, sizeof(mac));
  portEXIT_CRITICAL(&sampleLock);

  windows++;
  totalSamples += n;
  samplesSinceHeartbeat += n;

  Serial.println("Scanning for child...");
  if (n == 0) {
    Serial.println("Child NOT detected in this scan");
    return;
  }
  int rssi = medianOf(local, n);
  Serial.println("==============================");
  Serial.println("CHILD DETECTED");
  Serial.print("Station: ");
  Serial.println(STATION_NAME);
  Serial.print("Child ID: ");
  Serial.println(TARGET_NAME);
  Serial.print("MAC: ");
  Serial.println(mac);
  Serial.print("RSSI: ");
  Serial.print(rssi);
  Serial.println(" dBm");
  Serial.println("==============================");
}

void heartbeat() {
  uint32_t now = millis();
  float rate = samplesSinceHeartbeat * 1000.0f / (float)max<uint32_t>(1, now - lastHeartbeat);
  Serial.print("AMAN_HB station=");
  Serial.print(STATION_NAME);
  Serial.print(" fw=3 uptime=");
  Serial.print(now / 1000);
  Serial.print(" windows=");
  Serial.print(windows);
  Serial.print(" samples=");
  Serial.print(totalSamples);
  Serial.print(" rate=");
  Serial.println(rate, 1);
  samplesSinceHeartbeat = 0;
}

void setup() {
  Serial.begin(115200);
  delay(50);
  Serial.println(BOOT_BANNER);

  BLEDevice::init("");
  scanner = BLEDevice::getScan();
  // true = report every advertisement, not only the first one per scan
  scanner->setAdvertisedDeviceCallbacks(new ScanCallbacks(), true);
  scanner->setActiveScan(true);  // the device name is in the scan response
  scanner->setInterval(100);
  scanner->setWindow(95);
  startScan();

  windowStart = millis();
  lastHeartbeat = millis();
  heartbeat();
}

void loop() {
  uint32_t now = millis();
  if (!scanRunning) startScan();
  if (now - windowStart >= REPORT_MS) {
    windowStart += REPORT_MS;
    if (now - windowStart >= REPORT_MS) windowStart = now;  // fell behind: resync
    report();
  }
  if (now - lastHeartbeat >= HEARTBEAT_MS) {
    heartbeat();
    lastHeartbeat = now;
  }
  delay(5);
}
