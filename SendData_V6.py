import socket
import json
import serial
import time

# ---------------------------
# UART3 CONFIG (TX: GPIO4, RX: GPIO5)
# ---------------------------
UART3_PORT = "/dev/ttyAMA3"
BAUD = 115200

ser_tx = serial.Serial(
    port=UART3_PORT,
    baudrate=BAUD,
    timeout=0.1
)

# ---------------------------
# UDP CONFIG
# ---------------------------
UDP_IP = "127.0.0.1"

UDP_PORT_SHOCK = 6000        # shock packets
UDP_PORT_TPMS = 6001         # TPMS packets
UDP_PORT_TEMP_LEFT = 6002    # left tire temp
UDP_PORT_TEMP_RIGHT = 6003   # right tire temp

# sockets
sock_shock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock_shock.bind((UDP_IP, UDP_PORT_SHOCK))
sock_shock.setblocking(False)

sock_tpms = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock_tpms.bind((UDP_IP, UDP_PORT_TPMS))
sock_tpms.setblocking(False)

sock_temp_left = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock_temp_left.bind((UDP_IP, UDP_PORT_TEMP_LEFT))
sock_temp_left.setblocking(False)

sock_temp_right = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock_temp_right.bind((UDP_IP, UDP_PORT_TEMP_RIGHT))
sock_temp_right.setblocking(False)


# ---------------------------
# STORAGE FOR MOST-RECENT SENSOR VALUES
# ---------------------------
tpms = {"FL": None, "FR": None}
shock = {"right": None, "left": None}
temp_left = None
temp_right = None

packet_id = 0
last_send = time.time()


# ---------------------------
# SAFELY ROUND TO 3 DECIMALS
# ---------------------------
def r3(x):
    if x is None:
        return None
    try:
        return round(float(x), 3)
    except:
        return None


# ---------------------------
# PROCESS SHOCK + TPMS JSON PACKET
# ---------------------------
def process_packet(j):
    global tpms, shock

    src = j.get("source")

    # ---- TPMS (sensor 1 + sensor 2) ----
    if src in ["Sensor Left", "Sensor Right"]:
        psi = j.get("psi")
        if psi is None:
            return

        wheel = "FL" if src == "Sensor Left" else "FR"
        tpms[wheel] = r3(psi)

    # ---- SHOCK ----
    elif src == "Shock":
        if "right_in" in j:
            shock["right"] = r3(j["right_in"])
        if "left_in" in j:
            shock["left"] = r3(j["left_in"])


# ---------------------------
# Extract center temp from incoming tire-temp JSON
# ---------------------------
def parse_temp_json(text):
    try:
        j = json.loads(text)
        if "center" in j:
            return r3(j["center"])
    except:
        pass
    return None


print("Relay started. Listening on:")
print(f"  Shock:        UDP {UDP_PORT_SHOCK}")
print(f"  TPMS:         UDP {UDP_PORT_TPMS}")
print(f"  Temp Left:    UDP {UDP_PORT_TEMP_LEFT}")
print(f"  Temp Right:   UDP {UDP_PORT_TEMP_RIGHT}")


# ---------------------------
# MAIN LOOP
# ---------------------------
while True:

    # ----- SHOCK -----
    try:
        data, _ = sock_shock.recvfrom(2048)
        text = data.decode().strip()
        if text.startswith("{"):
            process_packet(json.loads(text))
    except BlockingIOError:
        pass

    # ----- TPMS -----
    try:
        data, _ = sock_tpms.recvfrom(2048)
        text = data.decode().strip()
        if text.startswith("{"):
            process_packet(json.loads(text))
    except BlockingIOError:
        pass

    # ----- LEFT TIRE TEMP -----
    try:
        data, _ = sock_temp_left.recvfrom(2048)
        text = data.decode().strip()
        val = parse_temp_json(text)
        if val is not None:
            temp_left = val
    except BlockingIOError:
        pass

    # ----- RIGHT TIRE TEMP -----
    try:
        data, _ = sock_temp_right.recvfrom(2048)
        text = data.decode().strip()
        val = parse_temp_json(text)
        if val is not None:
            temp_right = val
    except BlockingIOError:
        pass

    # ----- SEND UNIFIED PACKET (2 Hz) -----
    if time.time() - last_send >= 0.5:
        packet_id += 1

        out = {
            "id": packet_id,
            "tpms_fl": tpms["FL"],
            "tpms_fr": tpms["FR"],
            "shock_r": shock["right"],
            "shock_l": shock["left"],
            "temp_left": temp_left,
            "temp_right": temp_right,
            "timestamp": int(time.time() * 1000)
        }

        ser_tx.write((json.dumps(out) + "\n").encode())
        print("UART3 →", out)

        last_send = time.time()
