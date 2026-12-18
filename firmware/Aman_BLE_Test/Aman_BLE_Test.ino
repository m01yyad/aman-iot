#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEScan.h>
#include <BLEAdvertisedDevice.h>

BLEScan* scanner;

class ScanCallbacks : public BLEAdvertisedDeviceCallbacks {

  void onResult(BLEAdvertisedDevice device) override {

    Serial.println("----------------------------");

    Serial.print("Name: ");

    if (device.haveName()) {
      Serial.println(device.getName().c_str());
    } else {
      Serial.println("Unknown");
    }

    Serial.print("MAC: ");
    Serial.println(device.getAddress().toString().c_str());

    Serial.print("RSSI: ");
    Serial.print(device.getRSSI());
    Serial.println(" dBm");

    if (device.haveManufacturerData()) {

      auto data = device.getManufacturerData();

      Serial.print("Manufacturer Data: ");

      for (size_t i = 0; i < data.length(); i++) {
        Serial.printf("%02X ", (uint8_t)data[i]);
      }

      Serial.println();
    }

    if (device.haveServiceUUID()) {
      Serial.print("Service UUID: ");
      Serial.println(
        device.getServiceUUID().toString().c_str()
      );
    }
  }
};

void setup() {

  Serial.begin(115200);

  Serial.println("AMAN - BLE Scanner Starting");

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

  Serial.println("\n===== SCANNING =====");

  scanner->start(3, false);

  scanner->clearResults();

  Serial.println("===== SCAN FINISHED =====");

  delay(1000);
}