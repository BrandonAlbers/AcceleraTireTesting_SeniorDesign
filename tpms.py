
import asyncio
import time
from datetime import datetime
from collections import deque
from pathlib import Path

import matplotlib.pyplot as plt
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from bleak import BleakScanner
import socket, json

UDP_BRIDGE_ADDR = ("127.0.0.1", 6001)
udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


# ---------------- USER SETTINGS ----------------
SENSOR_1_MAC = "4A:89:00:00:EC:38".lower() #right
SENSOR_2_MAC = "4A:A0:00:00:B1:28".lower() #left

DURATION_SEC = 120                      # total run duration
TITLE = "Two TPMS (psi)"
PNG_PATH = Path("/tmp/twotpms_graph.png")
EXCEL_DIR = Path("/home/accelera/Data")
SHOW_LIVE_PLOT = False                 # set True to see live plot window
# ------------------------------------------------


# ---- Decode function (kept from your original) ----
def decode_pressure_only(payload: bytes):
    if len(payload) < 5:
        return None
    b0, b1, b2, b3, b4 = payload[:5]
    if b1 == 0x00:
        psi = (b2 - 146) / 10.0
        if psi < 0:
            return None
        kpa = psi * 6.89476
        return round(kpa, 1), round(psi, 2), "byte"
    elif b1 == 0x01:
        raw = (b2 << 8) | b3
        kpa = 77.2 + 0.00262 * raw
        psi = kpa * 0.14503774
        return round(kpa, 1), round(psi, 2), "u16"
    return None


# ---- Buffers ----
t0 = None  # first event epoch

# per-sensor series (for plotting)
t1, psi1, kpa1 = [], [], []
t2, psi2, kpa2 = [], [], []

# event log (for Excel)
log_t, log_sensor, log_kpa, log_psi, log_enc = [], [], [], [], []


def append_event(label: str, kpa: float, psi: float, enc: str):
    global t0
    now = time.time()
    if t0 is None:
        t0 = now
    trel = now - t0

    # per-sensor
    if label == "Sensor Left":
        t1.append(trel); psi1.append(psi); kpa1.append(kpa)
    else:
        t2.append(trel); psi2.append(psi); kpa2.append(kpa)
    packet = {
        "source": label,
        "time": trel,
        "psi": psi,
        "kpa": kpa,
        }
    udp_sock.sendto(json.dumps(packet).encode("utf-8"), UDP_BRIDGE_ADDR)
    print("JSON Packet:", packet)

    # event log row
    log_t.append(trel)
    log_sensor.append(label)
    log_kpa.append(kpa)
    log_psi.append(psi)
    log_enc.append(enc)


# ---- Live plot (optional) ----
def init_live_plot():
    plt.ion()
    fig, ax = plt.subplots(figsize=(12, 6))
    ax.set_title(f"{TITLE} — Live")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Pressure (psi)")
    ax.grid(True, alpha=0.3)
    l1, = ax.plot([], [], label="Sensor Left", linewidth=1.6)
    l2, = ax.plot([], [], label="Sensor Right", linewidth=1.6)
    ax.legend(loc="best")
    plt.tight_layout()
    return fig, ax, l1, l2


def update_live_plot(ax, l1, l2):
    l1.set_data(t1, psi1)
    l2.set_data(t2, psi2)
    ax.relim(); ax.autoscale_view()
    plt.pause(0.001)


# ---- Save outputs ----
def save_png():
    PNG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(12, 6))
    if t1:
        ax.plot(t1, psi1, label="Sensor Right", linewidth=1.6)
    if t2:
        ax.plot(t2, psi2, label="Sensor Left", linewidth=1.6)
    ax.set_title(f"{TITLE} — Run Summary")
    ax.set_xlabel("Time (s)"); ax.set_ylabel("Pressure (psi)")
    ax.grid(True, alpha=0.3); ax.legend(loc="best")
    plt.tight_layout()
    plt.savefig(PNG_PATH, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Graph saved -> {PNG_PATH}")


def save_excel():
    EXCEL_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime('%m-%d-%Y_at_%H:%M')
    xlsx = EXCEL_DIR / f"Two TPMS {ts}.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "Analog Input Data"

    # event log table
    ws.append(["Sample #", "Time (s)", "Sensor", "kPa", "psi", "Encoding"])
    for i, (ti, lab, kpa, psi, enc) in enumerate(zip(log_t, log_sensor, log_kpa, log_psi, log_enc)):
        ws.append([i, round(ti, 6), lab, round(kpa, 1), round(psi, 2), enc])

    # embed PNG
    sheet2 = wb.create_sheet("Data Graph")
    try:
        img = ExcelImage(str(PNG_PATH))
        sheet2.add_image(img, "A1")
    except Exception as e:
        print(f"Warning: couldn't embed PNG in Excel: {e}")

    wb.save(xlsx)
    print(f"Excel saved -> {xlsx}")


# ---- Scanner callback ----
def make_callback():
    def cb(device, adv):
        addr = (device.address or "").lower()
        label = "Sensor Right" if addr == SENSOR_1_MAC else ("Sensor Left" if addr == SENSOR_2_MAC else None)
        if not label:
            return
        mfg = adv.manufacturer_data or {}
        for _, payload in mfg.items():
            res = decode_pressure_only(payload)
            if res:
                kpa, psi, enc = res
                append_event(label, kpa, psi, enc)
                # lightweight console update
                if len(log_t) % 25 == 0:
                    print(f"[{len(log_t):5d}] {label}: {psi:.2f} psi ({kpa:.1f} kPa)")

    return cb


# ---- Main ----
async def main():
    print(f"Listening for TPMS:\n  Sensor Right: {SENSOR_1_MAC}\n  Sensor Left: {SENSOR_2_MAC}\n")
    scanner = BleakScanner(make_callback())

    # optional live plotting
    if SHOW_LIVE_PLOT:
        fig, ax, l1, l2 = init_live_plot()
    else:
        fig = ax = l1 = l2 = None

    await scanner.start()
    print(f"Scanning for {DURATION_SEC} seconds... (Ctrl+C to stop early)")
    start = time.time()

    try:
        while True:
            # update live window if enabled
            if SHOW_LIVE_PLOT and (t1 or t2):
                update_live_plot(ax, l1, l2)

            # timer end
            if time.time() - start >= DURATION_SEC:
                break

            await asyncio.sleep(0.1)
    except KeyboardInterrupt:
        print("Interrupted by user.")
    finally:
        await scanner.stop()
        if SHOW_LIVE_PLOT and plt.get_fignums():
            plt.close(fig)

        # save outputs
        save_png()
        save_excel()
        print("Done.")

if __name__ == "__main__":
    asyncio.run(main())



