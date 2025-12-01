from __future__ import print_function
import socket, json, time
import matplotlib.pyplot as plt
from datetime import datetime
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage

TITLE = "Tire Temp Left"
UDP_HOST, UDP_PORT = "127.0.0.1", 5001
MIRROR_PORT = 6002            # <-- NEW FORWARD PORT
DURATION_SEC = 120
PNG_PATH = "/tmp/tiretemp_left_graph.png"
EXCEL_DIR = "/home/accelera/Data"

# data buffers (relative time, shock-style)
t, inner, center, outer, ambient = [], [], [], [], []
t0 = None

def save_to_excel(time_data, inner_l, center_l, outer_l, ambient_l, png_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Analog Input Data"
    ws.append(["Sample #", "Time (s)", "Inner (°C)", "Center (°C)", "Outer (°C)", "Ambient (°C)"])
    for i, (ti, a, b, c, d) in enumerate(zip(time_data, inner_l, center_l, outer_l, ambient_l)):
        ws.append([i, round(ti, 6), round(a, 3), round(b, 3), round(c, 3), round(d, 3)])

    chart_sheet = wb.create_sheet("Data Graph")
    try:
        img = ExcelImage(png_path)
        chart_sheet.add_image(img, "A1")
    except Exception as e:
        print("Warn: couldn't embed PNG in Excel:", e)

    ts = datetime.now().strftime('%m-%d-%Y_at_%H:%M')
    xlsx = f"{EXCEL_DIR}/{TITLE} {ts}.xlsx"
    wb.save(xlsx)
    print("Excel saved ->", xlsx)

def save_png():
    fig, ax = plt.subplots(figsize=(12,6))
    ax.plot(t, inner,  label="Inner (°C)",  linewidth=1.6)
    ax.plot(t, center, label="Center (°C)", linewidth=1.6)
    ax.plot(t, outer,  label="Outer (°C)",  linewidth=1.6)
    ax.plot(t, ambient,label="Ambient (°C)",linewidth=1.6)
    ax.set_xlabel("Time (s)"); ax.set_ylabel("Temperature (°C)")
    ax.set_title(f"{TITLE} — Run Summary"); ax.legend(); ax.grid(True, alpha=.3)
    plt.tight_layout(); plt.savefig(PNG_PATH, dpi=150, bbox_inches="tight"); plt.close(fig)
    print("Graph saved ->", PNG_PATH)

def main():
    global t0
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((UDP_HOST, UDP_PORT))
    sock.settimeout(0.5)

    # NEW: mirror socket
    mirror_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    print(f"Recording from {UDP_HOST}:{UDP_PORT} for {DURATION_SEC}s ...")
    end = time.time() + DURATION_SEC
    while time.time() < end:
        try:
            data, _ = sock.recvfrom(4096)
        except socket.timeout:
            continue

        # --- NEW: Mirror the raw packet to port 6001 ---
        mirror_sock.sendto(data, (UDP_HOST, MIRROR_PORT))
        # ------------------------------------------------

        try:
            p = json.loads(data.decode("utf-8").strip())
            print("JSON Packet:", p)
            now = time.time()
            if t0 is None:
                t0 = now
            t.append(now - t0)
            inner.append(float(p.get("inner", 0.0)))
            center.append(float(p.get("center", 0.0)))
            outer.append(float(p.get("outer", 0.0)))
            ambient.append(float(p.get("ambient", 0.0)))
        except Exception as e:
            print("Parse error:", e)

    save_png()
    save_to_excel(t, inner, center, outer, ambient, PNG_PATH)

if __name__ == "__main__":
    main()
