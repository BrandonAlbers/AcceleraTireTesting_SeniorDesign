#!/usr/bin/env python3
import subprocess, time, json, os


# launch processes with small gaps so BLE handshakes don't collide
subprocess.Popen(["python3", "/home/accelera/daqhats/examples/python/mcc118/dualshocktravel.py"])
print("Dual shock travel started.")

subprocess.Popen(["python3", "/home/accelera/right_sensor_collect2.py"])
print("Left tire temp started.")

subprocess.Popen(["python3", "/home/accelera/left_sensor_collect2.py"])
print("Right tire temp started.")

subprocess.Popen(["python3", "/home/accelera/tpms.py"])
print("TPMS started")

subprocess.Popen(["python3", "/home/accelera/SendData_V6.py"])


#subprocess.Popen(["python3", "/home/accelera/senddata.py"])
