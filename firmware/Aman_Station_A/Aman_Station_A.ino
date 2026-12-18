#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

#define STATION_NAME "Station_A"
#define TARGET_NAME "AMAN_CHILD_001"

#define SERVICE_UUID \
"12345678-1234-1234-1234-123456789abc"

BLEScan* scanner;
volatile bool childDetected = false;

class ScanCallbacks : public BLEAdvertisedDeviceCallbacks {

  void onResult(BLEAdvertisedDevice device) override {

    bool nameMatch = device.haveName() &&
        String(device.getName().c_str()) == TARGET_NAME;

    bool uuidMatch =
        device.isAdvertisingService(BLEUUID(SERVICE_UUID));

    if (nameMatch || uuidMatch) {

      childDetected = true;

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
  }
};

void setup() {

  Serial.begin(115200);

  Serial.println("AMAN - Station A Starting");

  BLEDevice::init("");

  scanner = BLEDevice::getScan();

  scanner->setAdvertisedDeviceCallbacks(
    new ScanCallbacks()
  );

  scanner->setActiveScan(true);
  scanner->setInterval(100);
  scanner->setWindow(95);
}

void loop() {

  childDetected = false;

  Serial.println("Scanning for child...");

  scanner->start(2, false);

  if (!childDetected) {
    Serial.println("Child NOT detected in this scan");
  }

  scanner->clearResults();

  delay(500);
}