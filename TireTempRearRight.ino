#include <Wire.h>
#include <Adafruit_MLX90640.h>
#include <NimBLEDevice.h>

// I2C pins
#define SDA_PIN 11
#define SCL_PIN 12

// BLE UUIDs (unique characteristic for right tire)
#define SERVICE_UUID        "12345678-1234-1234-1234-1234567890ab"
#define CHARACTERISTIC_UUID "6E400004-B5A3-F393-E0A9-E50E24DCCA9E"

Adafruit_MLX90640 mlx;
float frame[32 * 24];

NimBLEServer* pServer = nullptr;
NimBLECharacteristic* pCharacteristic = nullptr;
bool deviceConnected = false;

float averageRegion(int xStart, int xEnd, int yStart, int yEnd) {
  float sum = 0;
  int count = 0;
  for (int y = yStart; y < yEnd; y++) {
    for (int x = xStart; x <= xEnd; x++) {
      sum += frame[y * 32 + x];
      count++;
    }
  }
  return (count > 0) ? sum / count : NAN;
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("MLX90640 Tire Temp BLE (Right) — SDA=11 SCL=12");

  // I2C setup
  Wire.begin(SDA_PIN, SCL_PIN);
  if (!mlx.begin(MLX90640_I2CADDR_DEFAULT, &Wire)) {
    Serial.println("MLX90640 not found! Check wiring and power.");
    while (1) delay(10);
  }

  mlx.setMode(MLX90640_INTERLEAVED);
  mlx.setResolution(MLX90640_ADC_18BIT);
  mlx.setRefreshRate(MLX90640_4_HZ);
  Serial.println("MLX90640 initialized successfully.");

  // BLE setup
  NimBLEDevice::init("TireTempSensorRight");
  NimBLEDevice::setPower(ESP_PWR_LVL_P9);

  pServer = NimBLEDevice::createServer();
  NimBLEService* pService = pServer->createService(SERVICE_UUID);

  pCharacteristic = pService->createCharacteristic(
      CHARACTERISTIC_UUID,
      NIMBLE_PROPERTY::READ | NIMBLE_PROPERTY::NOTIFY
  );

  pCharacteristic->setValue("Init");
  pService->start();

  NimBLEAdvertising* pAdvertising = NimBLEDevice::getAdvertising();
  pAdvertising->addServiceUUID(SERVICE_UUID);
  pAdvertising->start();

  Serial.println("BLE advertising started.");
}


void loop() {
  if (pServer->getConnectedCount() > 0) {
    if (!deviceConnected) {

      deviceConnected = true;
      Serial.println("BLE client connected.");
    }

    if (mlx.getFrame(frame) == 0) {
      float ambient = mlx.getTa();
      float inner  = averageRegion(14, 16, 16, 23);
      float center = averageRegion(14, 16, 8, 15);
      float outer  = averageRegion(14, 16, 0, 7);

      String payload = "{";
      payload += "\"tire\":\"right\",";
      payload += "\"inner\":" + String(inner, 1) + ",";
      payload += "\"center\":" + String(center, 1) + ",";
      payload += "\"outer\":" + String(outer, 1) + ",";
      payload += "\"ambient\":" + String(ambient, 1);
      payload += "}";

      pCharacteristic->setValue(payload.c_str());
      pCharacteristic->notify();

      Serial.println(payload);
    }

    delay(250);
  } else {
    if (deviceConnected) {
      deviceConnected = false;
      Serial.println("BLE client disconnected.");
    }
    delay(1000);
  }
}
