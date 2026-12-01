"""손떨림(가속도) + EMG 데이터 분석: CSV -> RMS, 대역 파워, EMG 지표, 그래프
사용법:  python analyze_tremor.py data.csv
CSV 형식: t_ms,ax_g,ay_g,az_g  또는  t_ms,ax_g,ay_g,az_g,emg1_V,emg2_V
필요 패키지: pip install numpy scipy matplotlib
"""
import sys
import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import butter, filtfilt, welch

trapz = getattr(np, "trapezoid", None) or np.trapz

# ---------- 설정 ----------
BAND = (4.0, 12.0)         # 떨림 대역 (Hz)
FILTER_BAND = (3.0, 14.0)  # 대역통과 필터 범위 (Hz)
TRIM_S = 3.0               # 시작 후 제외할 시간 (자세 잡는 움직임 제거)

# ---------- 1. 데이터 읽기 ----------
path = sys.argv[1] if len(sys.argv) > 1 else "data.csv"
rows = []
with open(path, encoding="utf-8", errors="ignore") as f:
    for line in f:
        parts = line.strip().split(",")
        if len(parts) not in (4, 6):
            continue
        try:
            rows.append([float(p) for p in parts])
        except ValueError:
            continue

ncol = len(rows[0]) if rows else 0
rows = [r for r in rows if len(r) == ncol]
data = np.array(rows)
if len(data) < 300:
    sys.exit("데이터가 너무 적습니다. CSV 내용을 확인하세요.")

t_all = (data[:, 0] - data[0, 0]) / 1000.0
keep = t_all >= TRIM_S
data = data[keep]
t = t_all[keep] - t_all[keep][0]
acc = data[:, 1:4]
has_emg = data.shape[1] == 6
fs = (len(t) - 1) / (t[-1] - t[0])
print(f"샘플 수: {len(t)}개 (처음 {TRIM_S:.0f}초 제외), 길이: {t[-1]:.1f}초, 샘플링: {fs:.1f}Hz")

# ---------- 2. 가속도: 대역통과 필터와 RMS ----------
b, a = butter(4, FILTER_BAND, btype="bandpass", fs=fs)
filt = np.column_stack([filtfilt(b, a, acc[:, i]) for i in range(3)])
rms_g = np.sqrt(np.mean(np.sum(filt ** 2, axis=1)))
print(f"[가속도] RMS 진폭: {rms_g * 1000:.2f} mg")

# ---------- 3. 가속도: 주파수 분석 ----------
nper = min(len(t), int(fs * 4))
psd = 0
for i in range(3):
    f_axis, p_axis = welch(acc[:, i] - acc[:, i].mean(), fs=fs,
                           nperseg=nper, noverlap=nper // 2)
    psd = psd + p_axis
f_axis = np.asarray(f_axis)
mask_peak = (f_axis >= FILTER_BAND[0]) & (f_axis <= FILTER_BAND[1])
peak_f = f_axis[mask_peak][np.argmax(psd[mask_peak])]
mask_band = (f_axis >= BAND[0]) & (f_axis <= BAND[1])
band_power = trapz(psd[mask_band], f_axis[mask_band])
total_power = trapz(psd[f_axis >= 1.0], f_axis[f_axis >= 1.0])
print(f"[가속도] 주파수 피크: {peak_f:.2f} Hz (참고용)")
print(f"[가속도] {BAND[0]:.0f}~{BAND[1]:.0f}Hz 대역 파워: {band_power * 1e6:.3f} (mg^2)")
print(f"[가속도] 대역 파워 비율: {band_power / total_power * 100:.1f}%")

# ---------- 4. EMG ----------
if has_emg:
    e1 = data[:, 4]
    e2 = data[:, 5]
    e1_rms_mv = np.std(e1 - e1.mean()) * 1000
    print(f"[EMG] Ch1 변동 RMS: {e1_rms_mv:.1f} mV (기준 평균 {e1.mean():.3f} V)")
    print(f"[EMG] Ch2 포락선 평균: {e2.mean():.3f} V, 최대: {e2.max():.3f} V")
    # 1초 구간별 떨림 세기와 EMG 포락선의 상관관계
    win = int(fs)
    n_win = len(t) // win
    if n_win >= 5:
        tr = [np.sqrt(np.mean(np.sum(filt[k*win:(k+1)*win] ** 2, axis=1))) for k in range(n_win)]
        em = [e2[k*win:(k+1)*win].mean() for k in range(n_win)]
        if np.std(tr) > 0 and np.std(em) > 0:
            r = np.corrcoef(tr, em)[0, 1]
            print(f"[EMG+가속도] 1초 구간 상관계수(떨림 세기 vs EMG 포락선): r = {r:.2f}")

# ---------- 5. 그래프 ----------
n_plot = 4 if has_emg else 3
fig, ax = plt.subplots(n_plot, 1, figsize=(9, 2.7 * n_plot + 1))
ax[0].plot(t, acc)
ax[0].set_title("Raw acceleration (x, y, z)")
ax[0].set_ylabel("g")
ax[0].legend(["x", "y", "z"], loc="upper right")

ax[1].plot(t, filt * 1000)
ax[1].set_title(f"Band-pass filtered ({FILTER_BAND[0]:.0f}-{FILTER_BAND[1]:.0f} Hz)  RMS = {rms_g*1000:.2f} mg")
ax[1].set_ylabel("mg")

ax[2].semilogy(f_axis, psd)
ax[2].axvspan(BAND[0], BAND[1], alpha=0.2)
ax[2].axvline(peak_f, linestyle="--")
ax[2].set_title(f"Power spectrum  (peak {peak_f:.2f} Hz)")
ax[2].set_xlabel("frequency (Hz)")
ax[2].set_ylabel("power")
ax[2].set_xlim(0, min(30, fs / 2))

if has_emg:
    ax[3].plot(t, e1, label="Ch1 (raw)", alpha=0.6)
    ax[3].plot(t, e2, label="Ch2 (envelope)")
    ax[3].set_title("EMG output")
    ax[3].set_xlabel("time (s)")
    ax[3].set_ylabel("V")
    ax[3].legend(loc="upper right")

plt.tight_layout()
out = path.rsplit(".", 1)[0] + "_result.png"
plt.savefig(out, dpi=150)
print(f"그래프 저장: {out}")
plt.show()