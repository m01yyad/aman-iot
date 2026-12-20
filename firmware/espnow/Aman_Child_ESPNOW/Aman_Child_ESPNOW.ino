/*
 * AMAN child tag: BLE beacon + ESP-NOW heartbeat + SOS button
 *
 * 1. BLE advertising, exactly as the original Aman_Child sketch
 *    (name AMAN_CHILD_001, same service UUID), so Station A/B and the
 *    laptop keep localizing the child as before.
 * 2. ESP-NOW: every second the tag broadcasts a small HEARTBEAT packet
 *    (child id, sequence number, uptime) on Wi-Fi channel 1. Station A,
 *    acting as the Gateway ESP, receives it and forwards it to the laptop.
 * 3. SOS: pressing the board's BOOT button (GPIO0) sends an SOS packet
 *    (repeated 3 times for reliability). The on-board LED blinks.
 *
 * Board: ESP32 Dev Module, Arduino core esp32 3.x.
 * If upload says "Sketch too big": Tools > Partition Scheme >
 * "Huge APP (3MB No OTA/1MB SPIFFS)".
 */

#include <BLEDevice.h>
#include <BLEUtils.h>
#include <BLEServer.h>
#include <BLEAdvertising.h>
#include <WiFi.h>
#include <esp_wifi.h>
#include <esp_now.h>

#define DEVICE_NAME "AMAN_CHILD_001"
#define SERVICE_UUID "12345678-1234-1234-1234-123456789abc"

#define ESPNOW_CHANNEL 1        // must match the gateway (Station A)
#define HEARTBEAT_MS 1000
#define SOS_BUTTON_PIN 0        // BOOT button on ESP32 dev boards (LOW when pressed)
#define LED_PIN 2               // on-board LED on most ESP32 dev boards

// Packet layout shared with the gateway (keep identical on both sides)
enum : uint8_t { PKT_HEARTBEAT = 1, PKT_SOS = 2 };

typedef struct __attribute__((packed)) {
  char magic[4];        // "AMAN"
  uint8_t version;      // 1
  uint8_t type;         // PKT_HEARTBEAT or PKT_SOS
  char child_id[16];    // "AMAN_CHILD_001"
  uint32_t seq;         // increases with every packet
  uint32_t uptime_ms;   // millis() of the tag
} AmanPacket;

static const uint8_t BROADCAST_ADDR[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

uint32_t seqNo = 0;
unsigned long lastHeartbeat = 0;
bool lastButton = HIGH;
unsigned long lastButtonChange = 0;
bool espNowReady = false;

bool sendPacket(uint8_t type) {
  if (!espNowReady) return false;
  AmanPacket p = {};
  memcpy(p.magic, "AMAN", 4);
  p.version = 1;
  p.type = type;
  strncpy(p.child_id, DEVICE_NAME, sizeof(p.child_id) - 1);
  p.seq = ++seqNo;
  p.uptime_ms = millis();
  return esp_now_send(BROADCAST_ADDR, (const uint8_t*)&p, sizeof(p)) == ESP_OK;
}

void setupBle() {
  BLEDevice::init(DEVICE_NAME);
  BLEServer* server = BLEDevice::createServer();
  BLEService* service = server->createService(SERVICE_UUID);
  service->start();

  BLEAdvertising* advertising = BLEDevice::getAdvertising();
  advertising->addServiceUUID(SERVICE_UUID);
  advertising->setScanResponse(true);
  advertising->setMinInterval(160);
  advertising->setMaxInterval(320);
  BLEDevice::startAdvertising();
}

void setupEspNow() {
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_channel(ESPNOW_CHANNEL, WIFI_SECOND_CHAN_NONE);

  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW init FAILED (BLE beacon still running)");
    return;
  }
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, BROADCAST_ADDR, 6);
  peer.channel = ESPNOW_CHANNEL;
  peer.ifidx = WIFI_IF_STA;
  peer.encrypt = false;
  if (esp_now_add_peer(&peer) != ESP_OK) {
    Serial.println("ESP-NOW add peer FAILED (BLE beacon still running)");
    return;
  }
  espNowReady = true;
}

void blink(int times) {
  for (int i = 0; i < times; i++) {
    digitalWrite(LED_PIN, HIGH);
    delay(80);
    digitalWrite(LED_PIN, LOW);
    delay(80);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(SOS_BUTTON_PIN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  setupEspNow();
  setupBle();

  Serial.println("======================");
  Serial.println("AMAN CHILD BEACON");
  Serial.println("BLE Broadcasting Started");
  Serial.println("Device: AMAN_CHILD_001");
  Serial.print("ESP-NOW: ");
  Serial.println(espNowReady ? "heartbeat on channel 1" : "unavailable");
  Serial.print("Tag MAC: ");
  Serial.println(WiFi.macAddress());
  Serial.println("======================");
}

void loop() {
  unsigned long now = millis();

  // Heartbeat
  if (now - lastHeartbeat >= HEARTBEAT_MS) {
    lastHeartbeat = now;
    sendPacket(PKT_HEARTBEAT);
  }

  // SOS button (debounced, fires once per press)
  bool b = digitalRead(SOS_BUTTON_PIN);
  if (b != lastButton && now - lastButtonChange > 50) {
    lastButtonChange = now;
    lastButton = b;
    if (b == LOW) {
      Serial.println("SOS button pressed");
      for (int i = 0; i < 3; i++) {
        sendPacket(PKT_SOS);
        delay(30);
      }
      blink(5);
    }
  }

  delay(10);
}
