"""PC용 코드: Pico가 보내는 값을 USB 시리얼로 받아 CSV로 저장합니다.
사용법:
    python record_serial.py            -> data_날짜시간.csv
    python record_serial.py rest       -> data_rest_날짜시간.csv  (이름표 붙이기)
    python record_serial.py rest COM5  -> 포트를 직접 지정
필요 패키지: pip install pyserial
주의: VS Code(MicroPico)나 Thonny가 Pico에 연결돼 있으면 포트가 사용 중이라 실패합니다.
      먼저 연결을 끊고(Disconnect) 실행하세요.
"""
import os
import subprocess
import sys
import time
from datetime import datetime

import serial
from serial.tools import list_ports

DURATION_S = 30   # Pico 코드의 DURATION_S와 같게

label = sys.argv[1] if len(sys.argv) > 1 else ""
port = sys.argv[2] if len(sys.argv) > 2 else None

# ---------- 포트 자동 찾기 (Raspberry Pi의 USB ID: 0x2E8A) ----------
if port is None:
    for p in list_ports.comports():
        if p.vid == 0x2E8A:
            port = p.device
            break
if port is None:
    print("Pico를 찾지 못했습니다. 연결된 포트 목록:")
    for p in list_ports.comports():
        print(" ", p.device, p.description)
    sys.exit("python record_serial.py 이름 COM번호  형태로 직접 지정하세요.")
print("포트:", port)

name = "data_" + (label + "_" if label else "") + datetime.now().strftime("%Y%m%d_%H%M%S") + ".csv"

try:
    ser = serial.Serial(port, 115200, timeout=1)
except serial.SerialException as e:
    sys.exit(f"포트를 열 수 없습니다: {e}\nVS Code/Thonny의 Pico 연결을 끊고 다시 시도하세요.")

# ---------- Pico 재시작 (main.py가 처음부터 실행되도록) ----------
ser.write(b"\x03\x03")   # Ctrl+C: 실행 중인 코드 중단
time.sleep(0.3)
ser.write(b"\x02")       # Ctrl+B: raw REPL 상태였다면 일반 REPL로 나오기
time.sleep(0.3)
ser.reset_input_buffer()
ser.write(b"\x04")       # Ctrl+D: 소프트 리셋 -> main.py 자동 실행
print(f"측정 시작: 약 {DURATION_S}초 기다리세요. 센서를 고정하거나 자세를 유지하세요.")

# ---------- 수신 ----------
rows = []
deadline = time.time() + DURATION_S + 20
last_print = 0
while time.time() < deadline:
    line = ser.readline().decode("utf-8", errors="ignore").strip()
    if not line:
        continue
    if line.startswith("#"):
        print(line)
        if "DONE" in line:
            break
        continue
    parts = line.split(",")
    if len(parts) in (4, 5, 6):
        try:
            rows.append([float(p) for p in parts])
        except ValueError:
            continue
        if time.time() - last_print > 5:
            print(f"  수신 중... {len(rows)}개")
            last_print = time.time()
    elif "Error" in line or "Traceback" in line:
        print(line)
ser.close()

if len(rows) < 100:
    sys.exit("데이터를 거의 받지 못했습니다. main.py가 Pico에 올라가 있는지, 배선을 확인하세요.")

ncols = max(len(r) for r in rows)
rows = [r for r in rows if len(r) == ncols]   # 열 수가 다른 깨진 줄은 버림
header = "t_ms,ax_g,ay_g,az_g" + {4: "", 5: ",emg_v", 6: ",emg1_V,emg2_V"}[ncols]
with open(name, "w", encoding="utf-8") as f:
    f.write(header + "\n")
    for r in rows:
        f.write(",".join("{:.2f}".format(r[0]) if i == 0 else "{:.4f}".format(v)
                         for i, v in enumerate(r)) + "\n")
print(f"저장 완료: {name} ({len(rows)}개)")

# ---------- 분석 코드가 같은 폴더에 있으면 바로 실행 ----------
here = os.path.dirname(os.path.abspath(__file__))
analyzer = os.path.join(here, "analyze_tremor.py")
if os.path.exists(analyzer):
    subprocess.run([sys.executable, analyzer, name])