"""
Dual Shock Travel — MCC 118 (Channels 0 & 3)
- Simultaneous scan of Right (CH0) and Left (CH3)
- Per-channel volts→inches calibration
- Baseline to first sample (zeroed display)
- Live plot for both traces
- Single Excel export with embedded chart
"""

from __future__ import print_function
from sys import stdout
from collections import deque
from datetime import datetime

import matplotlib.pyplot as plt
from daqhats import mcc118, OptionFlags, HatIDs, HatError
from daqhats_utils import select_hat_device, enum_mask_to_string, chan_list_to_mask

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
SHOW_LIVE_PLOT = False
import time, json, os, socket
SYNC_FILE = "/tmp/ble_sync.json"
UDP_BRIDGE_ADDR = ("127.0.01", 6000)
udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

def load_start_time(path=SYNC_FILE):
    """Return epoch seconds for the shared start; fallback to 'now' if missing."""
    try:
        with open(path, "r") as f:
            return float(json.load(f)["START_AT"])
    except Exception:
        return time.time()

CURSOR_BACK_2 = '\x1b[2D'
ERASE_TO_END_OF_LINE = '\x1b[0K'

# ---- Per-channel calibration  ----
# Right (CH0)
RIGHT_VMIN = 0.00053
RIGHT_VMAX = 5.20937
RIGHT_SCALE = 6.0 / (RIGHT_VMAX - RIGHT_VMIN)

# Left (CH3)
LEFT_VMIN = 0.003485
LEFT_VMAX = 5.2199
LEFT_SCALE = 6.0 / (LEFT_VMAX - LEFT_VMIN)


def volts_to_inches(voltage, vmin, vmax):
    inches = (voltage - vmin) * (6.0 / (vmax - vmin))
    if inches < 0.0:
        return 0.0
    if inches > 6.0:
        return 6.0
    return inches


def save_to_excel(time_data_list, right_in_list, left_in_list, graph_path, scan_rate):
    """Save collected data and graph to a single Excel file."""
    try:
        wb = Workbook()
        ws = wb.active
        ws.title = "Analog Input Data"

        # Header
        ws.append(["Sample #", "Time (s)", "Right (in)", "Left (in)"])

        # Rows
        for i, (t, r, l) in enumerate(zip(time_data_list, right_in_list, left_in_list)):
            ws.append([i, round(t, 6), round(r, 6), round(l, 6)])

        # Add chart image
        img = ExcelImage(graph_path)
        chart_sheet = wb.create_sheet("Data Graph")
        chart_sheet.add_image(img, "A1")

        timestamp = datetime.now().strftime('%m-%d-%Y_at_%H:%M')
        filename = f'/home/accelera/Data/Shock Travel Dual {timestamp}.xlsx'
        wb.save(filename)
        print(f"\nData saved to {filename}")
        return True
    except Exception as e:
        print(f"\nError saving to Excel: {e}")
        return False


def read_and_display_data(hat, samples_per_channel, channels, ax, scan_rate):
    """Read both channels simultaneously, update console + live graph, and return arrays for Excel."""
    num_channels = len(channels)
    read_request_size = 50
    timeout = 10.0

    # live buffers
    max_display_samples = 10000
    t_buf = deque(maxlen=max_display_samples)
    right_buf = deque(maxlen=max_display_samples)
    left_buf = deque(maxlen=max_display_samples)

    # excel buffers (preserve everything we grabbed)
    t_all = []
    r_all = []
    l_all = []

    total_samples_read = 0
    baseline_set = False
    base_right = 0.0
    base_left = 0.0

    while total_samples_read < samples_per_channel:
        rr = hat.a_in_scan_read(read_request_size, timeout)

        if rr.hardware_overrun:
            print('\n\nHardware overrun\n')
            break
        if rr.buffer_overrun:
            print('\n\nBuffer overrun\n')
            break

        samples_read_per_channel = int(len(rr.data) / num_channels)
        if samples_read_per_channel == 0:
            continue

        for i in range(samples_read_per_channel):
            # data order: [ch0, ch3, ch0, ch3, ...] per sample
            idx = i * num_channels
            v_right = rr.data[idx + 0]   # CH0
            v_left  = rr.data[idx + 1]   # CH3

            raw_right_in = volts_to_inches(v_right, RIGHT_VMIN, RIGHT_VMAX)
            raw_left_in  = volts_to_inches(v_left,  LEFT_VMIN,  LEFT_VMAX)

            if not baseline_set:
                base_right = raw_right_in
                base_left  = raw_left_in
                baseline_set = True

            right_in = raw_right_in - base_right
            left_in  = raw_left_in  - base_left

            # time
            t = total_samples_read / scan_rate
            
            packet = {
                "source": "Shock",
                "time": t,
                "right_in":right_in,
                "left_in": left_in,
                }
            udp_sock.sendto(json.dumps(packet).encode("utf-8"), UDP_BRIDGE_ADDR)
            

            # store for live plot and excel
            t_buf.append(t)
            right_buf.append(right_in)
            left_buf.append(left_in)

            t_all.append(t)
            r_all.append(right_in)
            l_all.append(left_in)

            total_samples_read += 1

        # console progress
        print('\r{:12}'.format(samples_read_per_channel),
              ' {:12} '.format(total_samples_read), end='')
        if samples_read_per_channel > 0:
            stdout.flush()

        # update plot
        ax.clear()
        ax.plot(list(t_buf), list(right_buf), label='Right (CH0)', linewidth=1.5)
        ax.plot(list(t_buf), list(left_buf),  label='Left (CH3)',  linewidth=1.5)
        ax.set_xlabel('Time (seconds)', fontsize=11)
        ax.set_ylabel('Distance (inches, zeroed to start)', fontsize=11)
        ax.set_title('Shock Travel (Right & Left) - Live', fontsize=13, fontweight='bold')
        ax.legend()
        ax.grid(True, alpha=0.3)
        plt.tight_layout()
        if SHOW_LIVE_PLOT:
            plt.pause(0.001)

    print('\n')
    return t_all, r_all, l_all


def main():
    # config
    channels = [0, 3]            # Right on CH0, Left on CH3
    channel_mask = chan_list_to_mask(channels)
    samples_per_channel = 5000   
    scan_rate = 50
    options = OptionFlags.DEFAULT

    try:
        address = select_hat_device(HatIDs.MCC_118)
        hat = mcc118(address)

        num_channels = len(channels)
        actual_rate = hat.a_in_scan_actual_rate(num_channels, scan_rate)

        print('\nMCC 118 dual-channel scan with graph + Excel')
        print('    Channels: ', ', '.join(map(str, channels)))
        print('    Requested scan rate: ', scan_rate)
        print('    Actual scan rate: ', actual_rate)
        print('    Samples per channel: ', samples_per_channel)
        print('    Options: ', enum_mask_to_string(OptionFlags, options))

        # live plot
        if SHOW_LIVE_PLOT:
            plt.ion()
            fig, ax = plt.subplots(figsize=(12, 6))
        else:
            fig, ax = plt.subplots(figsize=(12, 6))
            plt.ioff()

        # start scan
        # sync start with BLE scripts
        START_AT = load_start_time()
        now = time.time()
        if now < START_AT:
            time.sleep(START_AT - now)

        # start scan exactly at START_AT
        hat.a_in_scan_start(channel_mask, samples_per_channel, scan_rate, options)

        print('Starting scan ... Press Ctrl-C to stop\n')
        print('Samples Read    Scan Count')

        try:
            t_all, r_all, l_all = read_and_display_data(
                hat, samples_per_channel, channels, ax, actual_rate
            )
        except KeyboardInterrupt:
            print(CURSOR_BACK_2, ERASE_TO_END_OF_LINE, '\n')
            hat.a_in_scan_stop()
        finally:
            hat.a_in_scan_cleanup()

        # save graph then excel
        graph_filename = '/tmp/dual_shock_graph.png'
        plt.savefig(graph_filename, dpi=150, bbox_inches='tight')
        #plt.ioff()
        #plt.show()
        plt.close(fig)

        save_to_excel(t_all, r_all, l_all, graph_filename, actual_rate)

    except (HatError, ValueError) as err:
        print('\n', err)


if __name__ == '__main__':
    main()
