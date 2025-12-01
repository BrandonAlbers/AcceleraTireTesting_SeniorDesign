#!/usr/bin/env python3
"""
TPS_trigger1.py

- Loads one or more DBC files (no CLI required)
- Reads Arduino serial lines like: 0x1E0750C4 40 4F 74 2B 00 00 00 00
- Uses cantools to decode Holley CAN
- Extracts SENSOR_TPS using:
      base_id = raw_id & 0xFFFFFF00  (e.g. 0x1E0750C4 -> 0x1E075000)
      message id 0x1E075000, signal "SENSOR_TPS"
- Uses SENSOR_TPS as a trigger:
      if TPS > TRIGGER_TPS for TRIGGER_SECONDS continuously,
      and cooldown has expired, launch TRIGGER_SCRIPT.
"""

import sys, time, re, subprocess, os
import serial
import cantools

# ============================
# CONFIG - edit these values
# ============================
PORT = "/dev/ttyAMA5"              # serial device (e.g. /dev/serial0, /dev/ttyUSB0)
BAUD = 115200                      # must match Arduino sketch
DBC_FILES = ["/home/accelera/dominator.dbc"]  # change to the DBC(s) that contain SENSOR_TPS

TRIGGER_TPS = 60.0                 # percent threshold
TRIGGER_SECONDS = 2.0              # must exceed this continuously to trigger
TRIGGER_SCRIPT = "/home/accelera/start_collection.py"  # script to launch

PRINT_ALL = False                  # if True print debug info for every frame
CSV_LOG = None                     # e.g. "/home/pi/tps_log.csv" or None

COOLDOWN_SECONDS = 120             # 2 minute cooldown between triggers
# ============================

# internal constants
LINE_RE = re.compile(r"^0x([0-9A-Fa-f]{1,8})\s+(.+)$")

# Holley SENSOR_TPS info from DBC
TPS_MSG_ID = 0x1E075000
TPS_SIGNAL_NAME = "SENSOR_TPS"

# ------------ Serial line parsing ------------

def parse_line(line: str):
    """
    Parse a line like '0x1E0750C4 40 4F 74 2B 00 00 00 00'
    -> (raw_id:int, data:bytes) or None
    """
    m = LINE_RE.match(line.strip())
    if not m:
        return None
    raw_id = int(m.group(1), 16)
    parts = m.group(2).strip().split()
    parts = parts[:8]  # at most 8 bytes
    try:
        data = bytes(int(p, 16) for p in parts)
    except Exception:
        return None
    if len(data) < 8:
        data = data + bytes(8 - len(data))
    return raw_id, data

# ------------ Load DBCs ------------

dbs = []
for path in DBC_FILES:
    if not os.path.exists(path):
        print(f"[WARN] DBC not found: {path}", file=sys.stderr)
        continue
    try:
        db = cantools.database.load_file(path)
        dbs.append(db)
        print(f"[INFO] Loaded DBC: {path}", file=sys.stderr)
    except Exception as e:
        print(f"[ERROR] Failed to load DBC {path}: {e}", file=sys.stderr)

if not dbs:
    print("[ERROR] No DBCs loaded - exiting", file=sys.stderr)
    sys.exit(1)

# ------------ Optional CSV logging ------------

csv_file = None
if CSV_LOG:
    import csv
    new_file = not os.path.exists(CSV_LOG)
    csv_file = open(CSV_LOG, "a", newline="")
    csv_writer = csv.writer(csv_file)
    if new_file:
        csv_writer.writerow(["epoch_s", "can_id_hex", "tps_percent", "msg_name"])

def maybe_log(can_id: int, tps: float, msg_name: str):
    if csv_file:
        csv_writer.writerow(
            [f"{time.time():.3f}", f"0x{can_id:08X}", f"{tps:.3f}", msg_name]
        )
        csv_file.flush()

# ------------ Trigger state ------------

trigger_start = None      # when TPS first goes above threshold
triggered = False         # whether we've already triggered during this run
last_trigger_time = 0.0   # last time we actually fired the trigger

# ------------ Helpers ------------

def launch_trigger(script_path: str):
    """Launch the trigger script as a detached process (non-blocking)."""
    if not os.path.exists(script_path):
        print(f"[ERROR] trigger script not found: {script_path}", file=sys.stderr)
        return None
    if script_path.lower().endswith(".py"):
        proc = subprocess.Popen([sys.executable, script_path])
    else:
        proc = subprocess.Popen([script_path])
    print(f"[INFO] Launched trigger script PID={proc.pid}", file=sys.stderr)
    return proc

def get_sensor_tps(raw_id: int, data: bytes):
    """
    Extract SENSOR_TPS from this frame:

    - Compute base CAN ID as raw_id & 0xFFFFFF00
      (e.g. 0x1E0750C4 -> 0x1E075000)
    - If base ID != TPS_MSG_ID, return None.
    - Otherwise, decode with any loaded DBC that has that ID and
      return float(SENSOR_TPS), or None on failure.
    """
    base_id = raw_id & 0xFFFFFF00
    if base_id != TPS_MSG_ID:
        return None, None  # not the SENSOR_TPS message

    for db in dbs:
        try:
            msg = db.get_message_by_frame_id(TPS_MSG_ID)
        except KeyError:
            continue
        try:
            decoded = msg.decode(data)
        except Exception:
            continue

        if TPS_SIGNAL_NAME not in decoded:
            continue

        try:
            tps_val = float(decoded[TPS_SIGNAL_NAME])
        except Exception:
            continue

        return tps_val, msg.name

    return None, None

# ------------ Main loop ------------

def main():
    global trigger_start, triggered, last_trigger_time

    print(f"[INFO] Opening {PORT} @ {BAUD}", file=sys.stderr)
    try:
        ser = serial.Serial(PORT, BAUD, timeout=1)
    except Exception as e:
        print(f"[ERROR] Opening serial failed: {e}", file=sys.stderr)
        sys.exit(1)

    last_print = 0.0

    while True:
        raw = ser.readline()
        if not raw:
            continue

        # skip Arduino comments
        if raw.startswith(b"#"):
            continue

        try:
            line = raw.decode("ascii", errors="ignore").strip()
        except Exception:
            continue

        parsed = parse_line(line)
        if not parsed:
            if PRINT_ALL:
                print(f"[DBG] non-matching line: {line}")
            continue

        raw_id, data = parsed

        # Get SENSOR_TPS using the new mapping
        tps_val, msg_name = get_sensor_tps(raw_id, data)
        if tps_val is None:
            continue

        # clamp to 0–100
        tps_val = max(0.0, min(100.0, float(tps_val)))
        now = time.time()

        # periodic print
        if now - last_print > 0.05:
            print(
                f"SENSOR_TPS: {tps_val:.2f}%   "
                f"(msg={msg_name}, base_id=0x{(raw_id & 0xFFFFFF00):08X}, raw_id=0x{raw_id:08X})"
            )
            last_print = now

        maybe_log(raw_id & 0xFFFFFF00, tps_val, msg_name or "SENSOR_TPS")

        # ---------- Trigger logic driven by SENSOR_TPS ----------
        if tps_val > TRIGGER_TPS:
            if trigger_start is None:
                # TPS just went above the threshold
                trigger_start = now
            else:
                above_time = now - trigger_start
                if (
                    above_time >= TRIGGER_SECONDS
                    and not triggered
                    and (now - last_trigger_time) >= COOLDOWN_SECONDS
                ):
                    launch_trigger(TRIGGER_SCRIPT)
                    triggered = True
                    last_trigger_time = now
        else:
            # TPS dropped back below threshold → reset arming
            trigger_start = None
            # allow retrigger after cooldown (cooldown is checked above)
            triggered = False


if __name__ == "__main__":
    main()
