# Left_sensor_connect.py
import asyncio
import json
import socket
import random
import contextlib
from bleak import BleakClient, BleakError

ESP32_MAC = "48:CA:43:2E:DD:31"
CHAR_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
UDP_HOST, UDP_PORT = "127.0.0.1", 5001
CONNECT_TIMEOUT_S = 10.0
MAX_BACKOFF_S = 10.0

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setblocking(False)

def on_notify(sender, data: bytearray):
    try:
        obj = json.loads(data.decode("utf-8", errors="ignore"))
        msg = (json.dumps(obj) + "\n").encode("utf-8")
        sock.sendto(msg, (UDP_HOST, UDP_PORT))
    except Exception:
        sock.sendto(data + b"\n", (UDP_HOST, UDP_PORT))

async def wait_for_disconnect(client, event):
    while True:
        await asyncio.sleep(3.0)
        if not client.is_connected:
            print("BLE: Disconnect detected")
            event.set()
            return

async def connect_and_stream():
    print(f"Connecting to {ESP32_MAC} ...")
    client = BleakClient(ESP32_MAC, timeout=CONNECT_TIMEOUT_S)

    try:
        await client.connect()
        if not client.is_connected:
            raise BleakError("Failed to connect")

        print("Connected")

        print(f"Starting notifications for {CHAR_UUID} ...")
        await client.start_notify(CHAR_UUID, on_notify)

        disconnect_event = asyncio.Event()
        watcher = asyncio.create_task(wait_for_disconnect(client, disconnect_event))

        await disconnect_event.wait()

        watcher.cancel()
        with contextlib.suppress(Exception):
            await watcher

    finally:
        with contextlib.suppress(Exception):
            await client.disconnect()

async def connect_forever():
    backoff = 2.0
    while True:
        try:
            await connect_and_stream()
        except Exception as e:
            print("BLE error:", e)

        jitter = random.uniform(0.0, 0.5)
        delay = min(backoff + jitter, MAX_BACKOFF_S)
        print(f"Retrying in {delay:.1f}s...")
        await asyncio.sleep(delay)

        backoff = min(backoff * 1.8, MAX_BACKOFF_S)

if __name__ == "__main__":
    try:
        asyncio.run(connect_forever())
    except KeyboardInterrupt:
        print("Exiting")
 
