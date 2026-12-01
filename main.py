# ===== Pico용 코드: 가속도(GY-291) + EMG(PSL-iEMG2) 동시 측정 =====
# Pico에 main.py 이름으로 업로드하세요. 전원이 켜지면 30초 측정 후 CSV 형식으로 출력합니다.
# 배선: GY-291 SDA->GP0, SCL->GP1, VCC->3V3, GND->GND
#       EMG   파랑(Ch1)->GP26, 초록(Ch2 포락선)->GP27, 빨강->VBUS, 검정->GND
from machine import I2C, Pin, ADC
import struct
import time

SDA_PIN, SCL_PIN = 0, 1
SAMPLE_HZ = 100
DURATION_S = 30
ADDR = 0x53
SCALE_G = 0.0039

REG_DEVID = 0x00
REG_BW_RATE = 0x2C
REG_POWER_CTL = 0x2D
REG_DATA_FORMAT = 0x31
REG_DATAX0 = 0x32

i2c = I2C(0, sda=Pin(SDA_PIN), scl=Pin(SCL_PIN), freq=400000)
emg1 = ADC(26)
emg2 = ADC(27)

devices = i2c.scan()
print("# I2C devices:", [hex(d) for d in devices])
if ADDR not in devices:
    raise RuntimeError("GY-291 not found. Check wiring / address (0x53 or 0x1D).")
print("# DEVID:", hex(i2c.readfrom_mem(ADDR, REG_DEVID, 1)[0]))

i2c.writeto_mem(ADDR, REG_DATA_FORMAT, bytes([0x08]))  # full resolution, +-2g
i2c.writeto_mem(ADDR, REG_BW_RATE, bytes([0x0B]))      # 200Hz output rate
i2c.writeto_mem(ADDR, REG_POWER_CTL, bytes([0x08]))    # start measuring
time.sleep_ms(50)

def read_accel():
    x, y, z = struct.unpack("<hhh", i2c.readfrom_mem(ADDR, REG_DATAX0, 6))
    return x * SCALE_G, y * SCALE_G, z * SCALE_G

def volt(adc):
    return adc.read_u16() * 3.3 / 65535

period_us = 1_000_000 // SAMPLE_HZ
n_samples = SAMPLE_HZ * DURATION_S

print("t_ms,ax_g,ay_g,az_g,emg1_V,emg2_V")
start = time.ticks_us()
next_t = start
last_t = start
max_dt = 0

for i in range(n_samples):
    while time.ticks_diff(next_t, time.ticks_us()) > 0:
        pass
    now = time.ticks_us()
    ax, ay, az = read_accel()
    e1 = volt(emg1)
    e2 = volt(emg2)
    print("{:.2f},{:.4f},{:.4f},{:.4f},{:.4f},{:.4f}".format(
        time.ticks_diff(now, start) / 1000, ax, ay, az, e1, e2))
    dt = time.ticks_diff(now, last_t)
    if i > 0 and dt > max_dt:
        max_dt = dt
    last_t = now
    next_t = time.ticks_add(next_t, period_us)

total_s = time.ticks_diff(time.ticks_us(), start) / 1_000_000
print("# DONE: {} samples, avg {:.1f}Hz, max gap {:.1f}ms".format(
    n_samples, n_samples / total_s, max_dt / 1000))