/*
  - Output format (one line per frame):
      0x<ID> <B0> <B1> ... <B7>
    Example:
      0x123 01 A0 00 7F
    Uses thi library: https://github.com/coryjfowler/MCP_CAN_lib/tree/master
*/

#include <SPI.h>
#include <mcp_can.h>

// ---------- USER CONFIG ----------
#define CAN_CS_PIN     10          // MCP2515 CS on Nano D10
#define SERIAL_BAUD    115200
#define CAN_BITRATE    CAN_1000KBPS  // Set to match your bus (the ECU should be 500kbps)
// ---------------------------------

MCP_CAN CAN(CAN_CS_PIN);

void setup() {
  Serial.begin(SERIAL_BAUD);
  if (CAN_OK != CAN.begin(MCP_ANY, CAN_BITRATE, MCP_8MHZ)) {
    Serial.println(F("MCP2515 init FAIL"));
  }
  delay(100);
  CAN.setMode(MCP_NORMAL);
  delay(100);
}

void loop() {
  if (CAN_MSGAVAIL == CAN.checkReceive()) {
    unsigned long rxId;
    byte len = 0;
    byte buf[8];
    if (CAN.readMsgBuf(&rxId, &len, buf) == CAN_OK) {
      // Strip library flag bits; keep only the raw ID (11-bit or 29-bit)
      unsigned long id = rxId & 0x1FFFFFFFUL;

      Serial.print(F("0x"));
      Serial.print(id, HEX);

      for (byte i = 0; i < len && i < 8; i++) {
        Serial.print(' ');
        if (buf[i] < 0x10) Serial.print('0');
        Serial.print(buf[i], HEX);
      }
      Serial.println();
    }
  }
}
