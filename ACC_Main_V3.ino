/*
  Heltec ESP32-S3 LoRa V3
  Full JSON Forwarder (Pi ⇄ LoRa)
  ----------------------------------------------------
  - IS_ONBOARD = true  → Pi → LoRa (sender)
  - IS_ONBOARD = false → LoRa → Pi (receiver)
*/

#include "Arduino.h"
#include "heltec.h"
#include "LoRaWan_APP.h"
#include "HT_SSD1306Wire.h"

// ---------------- CONFIG ----------------
#define IS_ONBOARD   true     // true = sender, false = receiver
#define USB_BAUD     115200
#define BUFFER_SIZE  400      // increased to fit larger JSON

// UART to Raspberry Pi
HardwareSerial PiUART(1);       
#define RX_PIN 7                // Pi TX -> ESP32 RX
#define TX_PIN 8                // Pi RX -> ESP32 TX

// -------------- OLED / Globals ----------
SSD1306Wire oled(0x3c, 500000, SDA_OLED, SCL_OLED,
                 GEOMETRY_128_64, RST_OLED);

char txBuffer[BUFFER_SIZE];
String serialLine = "";
uint32_t txCount = 0;
uint32_t rxCount = 0;

// LoRa events
void OnTxDone();
void OnRxDone(uint8_t *payload, uint16_t size, int16_t rssi, int8_t snr);

RadioEvents_t RadioEvents = {
  .TxDone = OnTxDone,
  .RxDone = OnRxDone
};

// -------------------- Replace null → 0 --------------------
String fixNulls(String s) {
  s.replace(":null", ":0");
  s.replace(": null", ":0");
  return s;
}

// ---------- OLED ----------
static inline void VextON()  { pinMode(Vext, OUTPUT); digitalWrite(Vext, LOW); }
static inline void VextOFF() { pinMode(Vext, OUTPUT); digitalWrite(Vext, HIGH); }

void drawOLED() {
  oled.clear();
  oled.setTextAlignment(TEXT_ALIGN_LEFT);
  oled.setFont(ArialMT_Plain_10);
  oled.drawString(0, 0, IS_ONBOARD ? "ONBOARD: TX → LoRa" : "OFFBOARD: RX → Pi");
  oled.drawString(0, 12, String("TX: ") + txCount + "   RX: " + rxCount);
  oled.display();
}

// ---------------- SETUP ----------------
void setup() {
  Serial.begin(USB_BAUD);
  PiUART.begin(115200, SERIAL_8N1, RX_PIN, TX_PIN);

  Mcu.begin(HELTEC_BOARD, SLOW_CLK_TPYE);

  VextON();
  delay(80);
  oled.init();
  oled.clear();
  oled.display();

  // Init LoRa
  Radio.Init(&RadioEvents);
  Radio.SetChannel(915000000);

  Radio.SetTxConfig(MODEM_LORA, 20, 0, 0,
                    7, 1, 8, false,
                    true, 0, 0, false, 3000);

  Radio.SetRxConfig(MODEM_LORA, 0, 7, 1, 0,
                    8, 0, false,
                    0, true, 0, 0, false, true);

  if (!IS_ONBOARD) Radio.Rx(0);

  drawOLED();
}

// ---------------- MAIN LOOP ----------------
void loop() {
  Radio.IrqProcess();
  drawOLED();

  // ---------------- TX MODE (Pi → LoRa) ----------------
  if (IS_ONBOARD) {
    while (PiUART.available()) {

      char c = PiUART.read();

      if (c == '\n') {
        serialLine.trim();
        if (serialLine.length() > 0 && serialLine.length() < BUFFER_SIZE - 4) {
          // Prepare buffer
          serialLine.toCharArray(txBuffer, BUFFER_SIZE);

          // Send raw JSON
          Radio.Send((uint8_t*)txBuffer, strlen(txBuffer));
          txCount++;

          Serial.println("[TX] " + serialLine);
        }
        serialLine = "";
      }
      else {
        serialLine += c;
        if (serialLine.length() >= BUFFER_SIZE - 2)
          serialLine = "";  // overflow protection
      }
    }
  }
}

// ---------------- LORA CALLBACKS ----------------
void OnTxDone() {
  // TX-only mode: no action
}

// Receives LoRa JSON and forwards to Pi
void OnRxDone(uint8_t *payload, uint16_t size, int16_t rssi, int8_t snr) {
  rxCount++;

  // Convert to string
  String json = "";
  for (int i = 0; i < size; i++) json += (char)payload[i];
  json.trim();

  // Clean nulls
  json = fixNulls(json);

  // Append RSSI/SNR
  if (json.endsWith("}"))
    json.remove(json.length() - 1);

  json += String(",\"RSSI\":") + rssi +
          String(",\"SNR\":") + snr + "}";

  // Send to Pi
  PiUART.println(json);

  // Debug
  Serial.println("[RX] " + json);

  // Listen again
  Radio.Rx(0);
}
