import math
import time
from machine import ADC, I2C, Pin

# ==========================================
# 1. 하드웨어 설정 (Pico 2 W 배선 기준)
# - GY-291: VCC->3V3(36), GND->GND, SDA->GP0(1), SCL->GP1(2)
# - PSL-iEMG2: 5V->VBUS(40), GND->GND(38), Ch1->GP26(31), Ch2->GP27(32)
# ==========================================
i2c = I2C(0, sda=Pin(0), scl=Pin(1), freq=400000)
adc_ch1 = ADC(Pin(26))
adc_ch2 = ADC(Pin(27))

ADXL345_ADDR = 0x53


def init_adxl345():
  # POWER_CTL (0x2D): 측정 모드(0x08)
  i2c.writeto_mem(ADXL345_ADDR, 0x2D, b"\x08")
  # DATA_FORMAT (0x31): Full-res + +-4g (0x09)
  i2c.writeto_mem(ADXL345_ADDR, 0x31, b"\x09")


def read_acc_mg():
  data = i2c.readfrom_mem(ADXL345_ADDR, 0x32, 6)
  x = int.from_bytes(data[0:2], "little")
  y = int.from_bytes(data[2:4], "little")
  z = int.from_bytes(data[4:6], "little")
  if x & 0x8000:
    x -= 0x10000
  if y & 0x8000:
    y -= 0x10000
  if z & 0x8000:
    z -= 0x10000
  # 약 3.9 mg/LSB
  return x * 3.9, y * 3.9, z * 3.9


def read_emg_mv(use_ch2=False):
  adc = adc_ch2 if use_ch2 else adc_ch1
  return (adc.read_u16() / 65535.0) * 3300.0


# ==========================================
# 2. 신호 계산 및 유틸 함수
# ==========================================
def calc_rms(vals):
  if not vals:
    return 0.0
  mean_v = sum(vals) / len(vals)
  return math.sqrt(sum((v - mean_v) ** 2 for v in vals) / len(vals))


def eval_1sec(ax_b, ay_b, az_b, emg_b, acc_th, emg_th):
  acc_rms = math.sqrt(
      calc_rms(ax_b) ** 2 + calc_rms(ay_b) ** 2 + calc_rms(az_b) ** 2
  )
  emg_rms = calc_rms(emg_b)
  passed = (acc_rms <= acc_th) and (emg_rms <= emg_th)
  return acc_rms, emg_rms, passed


def countdown(msg, sec=5):
  print("\n%s" % msg)
  for i in range(sec, 0, -1):
    print("  %d..." % i)
    time.sleep(1)


# ==========================================
# 3. 1단계: 안정도 측정
# ==========================================
def measure_stability(duration_sec=5, fs=100, use_ch2=False):
  print("\n=== [1단계] 안정도 측정 (%d초) ===" % duration_sec)
  dt_us = int(1_000_000 / fs)
  acc_list = []
  emg_list = []

  for sec in range(1, duration_sec + 1):
    ax_b, ay_b, az_b, emg_b = [], [], [], []
    for _ in range(fs):
      t0 = time.ticks_us()
      ax, ay, az = read_acc_mg()
      emg = read_emg_mv(use_ch2=use_ch2)

      ax_b.append(ax)
      ay_b.append(ay)
      az_b.append(az)
      emg_b.append(emg)

      elapsed = time.ticks_diff(time.ticks_us(), t0)
      if elapsed < dt_us:
        time.sleep_us(dt_us - elapsed)

    acc_rms = math.sqrt(
        calc_rms(ax_b) ** 2 + calc_rms(ay_b) ** 2 + calc_rms(az_b) ** 2
    )
    emg_rms = calc_rms(emg_b)
    acc_list.append(acc_rms)
    emg_list.append(emg_rms)

    print("  측정 %2d초 | acc: %5.2f mg | emg: %5.2f mV" % (sec, acc_rms, emg_rms))

  avg_acc = sum(acc_list) / duration_sec
  avg_emg = sum(emg_list) / duration_sec
  max_acc = max(acc_list)
  max_emg = max(emg_list)

  print(
      "[측정 결과] 평균 acc: %.2f mg (최대 %.2f) | 평균 emg: %.2f mV (최대"
      " %.2f)" % (avg_acc, max_acc, avg_emg, max_emg)
  )
  return {
      "avg_acc": avg_acc,
      "avg_emg": avg_emg,
      "max_acc": max_acc,
      "max_emg": max_emg,
  }


# ==========================================
# 4. 2단계: 1초 단위 안정도 챌린지
# ==========================================
def run_challenge(
    label, duration_sec=10, fs=100, acc_th=12.0, emg_th=25.0, use_ch2=False
):
  print("\n=== [%s] 안정도 챌린지 시작 (%d초) ===" % (label, duration_sec))
  print(
      "기준값 -> acc <= %.2f mg, emg <= %.2f mV" % (acc_th, emg_th)
  )
  dt_us = int(1_000_000 / fs)

  pass_sec = 0
  streak = 0
  max_streak = 0
  acc_list = []
  emg_list = []

  for sec in range(1, duration_sec + 1):
    ax_b, ay_b, az_b, emg_b = [], [], [], []

    for _ in range(fs):
      t0 = time.ticks_us()
      ax, ay, az = read_acc_mg()
      emg = read_emg_mv(use_ch2=use_ch2)

      ax_b.append(ax)
      ay_b.append(ay)
      az_b.append(az)
      emg_b.append(emg)

      elapsed = time.ticks_diff(time.ticks_us(), t0)
      if elapsed < dt_us:
        time.sleep_us(dt_us - elapsed)

    acc_rms, emg_rms, passed = eval_1sec(ax_b, ay_b, az_b, emg_b, acc_th, emg_th)
    acc_list.append(acc_rms)
    emg_list.append(emg_rms)

    if passed:
      pass_sec += 1
      streak += 1
      if streak > max_streak:
        max_streak = streak
      state = "유지(PASS)"
    else:
      streak = 0
      state = "이탈(FAIL)"

    now_score = (pass_sec / sec) * 100.0
    print(
        "%2d초 | %-9s | acc: %5.2f | emg: %5.2f | 연속: %2d초 | 점수: %5.1f%%"
        % (sec, state, acc_rms, emg_rms, streak, now_score)
    )

  score = (pass_sec / duration_sec) * 100.0
  avg_acc = sum(acc_list) / duration_sec
  avg_emg = sum(emg_list) / duration_sec
  fail_sec = duration_sec - pass_sec

  print(
      "[%s] 최종 점수: %.1f%% (%d/%d초 유지, 이탈 %d초, 최대연속 %d초)"
      % (label, score, pass_sec, duration_sec, fail_sec, max_streak)
  )
  return {
      "score": score,
      "pass_sec": pass_sec,
      "fail_sec": fail_sec,
      "max_streak": max_streak,
      "avg_acc": avg_acc,
      "avg_emg": avg_emg,
  }


# ==========================================
# 5. 3단계: 전(PRE) / 후(POST) 비교 요약
# ==========================================
def print_comparison(baseline, pre, post):
  score_diff = post["score"] - pre["score"]
  acc_diff = post["avg_acc"] - pre["avg_acc"]
  emg_diff = post["avg_emg"] - pre["avg_emg"]

  print("\n================ 전 / 후 결과 비교 ================")
  print(
      "초기 측정 기준 -> 평균 acc: %.2f mg | 평균 emg: %.2f mV"
      % (baseline["avg_acc"], baseline["avg_emg"])
  )
  print(
      "점수 변화: %.1f%% -> %.1f%% (%+.1f%%p)"
      % (pre["score"], post["score"], score_diff)
  )
  print(
      "유지 시간: %d초 -> %d초 (%+d초)"
      % (pre["pass_sec"], post["pass_sec"], post["pass_sec"] - pre["pass_sec"])
  )
  print(
      "최대 연속 유지: %d초 -> %d초" % (pre["max_streak"], post["max_streak"])
  )
  print(
      "평균 acc: %.2f mg -> %.2f mg (%+.2f mg)"
      % (pre["avg_acc"], post["avg_acc"], acc_diff)
  )
  print(
      "평균 emg: %.2f mV -> %.2f mV (%+.2f mV)"
      % (pre["avg_emg"], post["avg_emg"], emg_diff)
  )

  # 한 줄 요약 코멘트
  if score_diff > 0:
    summary = "점수가 상승했습니다. 안정 유지 시간과 연속 기록이 늘었습니다."
  elif score_diff < 0:
    if acc_diff >= emg_diff:
      summary = "점수가 하락했습니다. 주로 진동(acc) 증가가 이탈에 영향을 줬습니다."
    else:
      summary = "점수가 하락했습니다. 주로 근활성(emg) 증가가 이탈에 영향을 줬습니다."
  else:
    summary = "점수가 동일하게 유지되었습니다."
  print("요약: " + summary)


# ==========================================
# 6. 메인 실행
# ==========================================
init_adxl345()

FS = 100
MEASURE_SEC = 5
CHALLENGE_SEC = 10
USE_CH2 = False  # Ch2(GP27)를 쓰려면 True로 변경

AUTO_THRESHOLD = True  # 측정값 기반 자동 기준선 설정 여부
FIXED_ACC_TH = 12.0
FIXED_EMG_TH = 25.0

countdown("안정도 측정을 시작합니다.", sec=3)
base = measure_stability(duration_sec=MEASURE_SEC, fs=FS, use_ch2=USE_CH2)

if AUTO_THRESHOLD:
  # 미세 노이즈에 너무 예민하지 않도록 여유 계수 부여 (최소 하한선 보정)
  acc_th = max(base["avg_acc"] * 1.35, 10.0)
  emg_th = max(base["avg_emg"] * 1.5, 20.0)
else:
  acc_th = FIXED_ACC_TH
  emg_th = FIXED_EMG_TH

countdown("전(PRE) 챌린지를 준비하세요!", sec=5)
pre = run_challenge(
    "PRE",
    duration_sec=CHALLENGE_SEC,
    fs=FS,
    acc_th=acc_th,
    emg_th=emg_th,
    use_ch2=USE_CH2,
)

countdown("중간 동작/휴식 후 후(POST) 챌린지를 준비하세요!", sec=5)
post = run_challenge(
    "POST",
    duration_sec=CHALLENGE_SEC,
    fs=FS,
    acc_th=acc_th,
    
    emg_th=emg_th,
    use_ch2=USE_CH2,
)

print_comparison(base, pre, post)