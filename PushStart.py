from gpiozero import Button
from signal import pause
import subprocess

button = Button(17, pull_up=True)

def on_press():
    print("Button pressed!")
    # Example: Run a command or script
    
    subprocess.Popen(["python3", "/home/accelera/daqhats/examples/python/mcc118/dualshocktravel.py"])
    #print("Dual shock travel started.")

    subprocess.Popen(["python3", "/home/accelera/left_sensor_collect2.py"])
    #print("Left tire temp started.")
  

    subprocess.Popen(["python3", "/home/accelera/right_sensor_collect2.py"])
    #print("Right tire temp started.")
    subprocess.Popen(["python3", "/home/accelera/tpms.py"])

   # print(f"Both sensors armed. Collection will start at epoch {start_at:.3f}.")
    subprocess.Popen(["python3", "/home/accelera/SendData_V6.py"])

button.when_pressed = on_press

print("Waiting for button press...")
pause()  # Keeps script running
