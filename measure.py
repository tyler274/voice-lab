import json
import sys
from pathlib import Path

import numpy as np
import parselmouth
import soundfile as sf
from scipy.ndimage import maximum_filter1d
from scipy.stats import spearmanr

folder = Path(sys.argv[1])
m = json.loads((folder / "metrics.json").read_text())
seconds = m["seconds"]


def load(k):
    x, r = sf.read(folder / (k + ".wav"))
    assert r == 16000
    timestamps = np.load(folder / (k + ".npy"))[:, 1]
    assert len(x) == len(timestamps) * 160
    rms = np.sqrt(np.mean(x.reshape(-1, 160) ** 2, axis=1))
    t0 = np.median(timestamps - np.arange(len(rms)) * 0.01)
    return x, rms, t0, timestamps


x, a, ti, ts = load("input")
y, b, to, ty = load("output")
offset = to - ti


# Separate phrases by at least 180 ms of quiet. Search beyond the acceptance cutoff.
def onsets(rms):
    active = np.flatnonzero(rms > np.percentile(rms, 95) * 0.09)
    return [
        int(i)
        for i in active[np.diff(active, prepend=-100) > 18]
        if np.count_nonzero(rms[i : i + 12] > np.percentile(rms, 95) * 0.09) >= 4
    ]


starts = [i for i in onsets(a) if i < seconds * 100]
output_threshold = 0.09 * np.percentile(b, 95)


def envelope(x):
    return np.log1p(x * 100)


def align(i):
    aa = envelope(a[max(0, i - 20) : i + 80])
    base = max(0, i - 20)
    matches = []
    for shift in range(-round(offset * 100), 100 - round(offset * 100)):
        start = base + shift
        if start < 0 or start + len(aa) > len(b):
            continue
        bb = envelope(b[start : start + len(aa)])
        if bb.std() > 0.01:
            matches.append((np.corrcoef(aa, bb)[0, 1], shift))
    if not matches:
        return None
    corr, shift = max(matches)
    if corr < 0.55:
        return None
    # Refine the envelope lag using the first sustained energy rise in the matched window.
    width = 10
    left = max(0, i + shift - width)
    right = i + shift + width + 1
    local = b[left:right] > output_threshold
    candidates = np.flatnonzero(
        np.convolve(local.astype(int), np.ones(3), "valid") >= 2
    )
    if not len(candidates):
        return None
    j = left + int(candidates[0])
    if not local[j - left]:
        j += 1
    return {
        "input_s": i * 0.01,
        "delay_ms": round((ty[j] - ts[i]) * 1000, 1),
        "corr": round(float(corr), 3),
        "lag_ms": round((ty[i + shift] - ts[i]) * 1000, 1),
        "shift_frames": shift,
    }


rows = [align(i) for i in starts]
ok = [v for v in rows if v]
delays = [v["delay_ms"] for v in ok]
assert delays
stats = np.array(m["stats"])
chunks = np.array(m["chunks"])
q = stats[:, 1]
mem = stats[:, 2] / 2**20
lag = round(np.median([v["shift_frames"] for v in ok])) * 160
# Count missing speech in aligned 100 ms windows, not silence in the original performance.
active = a[: seconds * 100].reshape(-1, 10).max(axis=1) > 0.02
aligned = (
    b[round(lag / 160) : round(lag / 160) + seconds * 100].reshape(-1, 10).max(axis=1)
)
lost = int(np.sum(active & (maximum_filter1d(aligned, 3) < 0.002)))


def pitch(z):
    return (
        parselmouth.Sound(z, sampling_frequency=16000)
        .to_pitch(time_step=0.01, pitch_floor=65, pitch_ceiling=500)
        .selected_array["frequency"]
    )


rate = 16000 * min(seconds, 30)
u, v = pitch(x[:rate]), pitch(y[lag : lag + rate])
mask = (u > 0) & (v > 0)
rs = float(spearmanr(u[mask], v[mask]).statistic)


def summary(z):
    return np.round(np.percentile(z, [50, 95, 100]), 2).tolist()


growth = float(np.median(q[-50:]) - np.median(q[10:60]))
result = {
    "seconds": seconds,
    "matched": len(ok),
    "missed": [i / 100 for i, r in zip(starts, rows) if not r],
    "delay_ms": summary(delays),
    "lag_ms": summary([r["lag_ms"] for r in ok]),
    "failures": m["failures"],
    "missing_windows": lost,
    "queue_frames": summary(q),
    "queue_growth_frames": growth,
    "rss_change_mib": round(float(mem[-1] - mem[10]), 2),
    "chunk_ms": summary(chunks[:, 3]),
    "input_clock_jitter_ms": summary(abs(ts - np.arange(len(ts)) * 0.01 - ti) * 1000),
    "output_clock_jitter_ms": summary(abs(ty - np.arange(len(ty)) * 0.01 - to) * 1000),
    "pitch_spearman": round(rs, 3),
    "median_hz": [round(float(np.median(k[mask])), 1) for k in (u, v)],
    "first_output_s": round(float(np.flatnonzero(b > 0.01)[0] * 0.01 + offset), 3),
}
result["pass"] = bool(
    seconds >= 300
    and len(ok) == len(starts)
    and starts
    and not lost
    and not m["failures"]
    and max(delays) <= 500
    and growth <= 1
    and stats[-1, 0] >= seconds
    and chunks[-1, 1] >= seconds * 16000
)
print(result)
(folder / "summary.json").write_text(json.dumps(dict(**result, onsets=rows), indent=2))
for k, z in [("original", x), ("converted", y[lag:])]:
    sf.write(folder / (k + ".wav"), z[: 16 * 16000], 16000)
