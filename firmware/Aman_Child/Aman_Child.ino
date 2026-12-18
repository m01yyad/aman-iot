#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEServer.h>
#include <BLEAdvertising.h>

#define DEVICE_NAME "AMAN_CHILD_001"

#define SERVICE_UUID \
"12345678-1234-1234-1234-123456789abc"

void setup() {

  Serial.begin(115200);

  BLEDevice::init(DEVICE_NAME);

  BLEServer* server = BLEDevice::createServer();

  BLEService* service =
      server->createService(SERVICE_UUID);

  service->start();

  BLEAdvertising* advertising =
      BLEDevice::getAdvertising();

  advertising->addServiceUUID(SERVICE_UUID);

  advertising->setScanResponse(true);

  advertising->setMinInterval(160);
  advertising->setMaxInterval(320);

  BLEDevice::startAdvertising();

  Serial.println("======================");
  Serial.println("AMAN CHILD BEACON");
  Serial.println("BLE Broadcasting Started");
  Serial.println("Device: AMAN_CHILD_001");
  Serial.println("======================");
}

void loop() {
  delay(1000);
}