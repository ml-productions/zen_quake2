# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# gen_drone_sounds.py -- generate the sentry drone's sounds into
# baseq2/sound/drone/: hum (looping hover drone), sight (two-tone alert),
# fire (blaster zap), pain (electrical crackle), death (falling whine),
# idle (scanner chirps). 22050 Hz, 16-bit mono.
#
# Author: Len Mudgett

import math
import struct
import wave

from q2gen import ROOT, hash01

RATE = 22050
OUT_DIR = ROOT / "baseq2" / "sound" / "drone"


def noise(i, salt):
    return hash01(i, salt, 77) * 2.0 - 1.0


def env(t, length, attack=0.005, release=0.03):
    a = min(1.0, t / attack) if attack > 0 else 1.0
    r = min(1.0, (length - t) / release) if release > 0 else 1.0
    return max(0.0, min(a, r))


def hum():
    # exactly 0.5 s of whole cycles so the loop is seamless: 72 Hz base
    # (36 cycles), harmonics, and an 8 Hz throb (4 cycles)
    n = RATE // 2
    out = []
    for i in range(n):
        t = i / RATE
        s = (0.5 * math.sin(2 * math.pi * 72 * t)
             + 0.25 * math.sin(2 * math.pi * 144 * t + 0.6)
             + 0.12 * math.sin(2 * math.pi * 216 * t + 1.1)
             + 0.05 * math.sin(2 * math.pi * 1080 * t))
        s *= 0.8 + 0.2 * math.sin(2 * math.pi * 8 * t)
        out.append(0.45 * s)
    return out


def sight():
    out = []
    for f, dur in ((880.0, 0.09), (0.0, 0.03), (1320.0, 0.14)):
        n = int(RATE * dur)
        for i in range(n):
            t = i / RATE
            s = 0.0 if f == 0 else math.copysign(1.0, math.sin(2 * math.pi * f * t)) * 0.35
            out.append(s * env(t, dur, 0.004, 0.02))
    return out


def fire():
    dur = 0.16
    out = []
    phase = 0.0
    for i in range(int(RATE * dur)):
        t = i / RATE
        f = 1900.0 * math.exp(-t * 14.0) + 300.0
        phase += f / RATE
        saw = 2.0 * (phase - math.floor(phase + 0.5))
        s = 0.55 * saw + 0.25 * noise(i, 1) * math.exp(-t * 30.0)
        out.append(s * env(t, dur, 0.002, 0.04))
    return out


def pain():
    dur = 0.3
    out = []
    for i in range(int(RATE * dur)):
        t = i / RATE
        burst = 1.0 if hash01(i // 300, 0, 5) > 0.35 else 0.15   # crackle gating
        s = 0.5 * noise(i, 2) * burst + 0.25 * math.sin(2 * math.pi * 120 * t)
        out.append(s * env(t, dur, 0.003, 0.08) * (1.0 - 0.6 * t / dur))
    return out


def death():
    dur = 1.1
    out = []
    phase = 0.0
    for i in range(int(RATE * dur)):
        t = i / RATE
        f = 900.0 * math.exp(-t * 2.2) + 60.0
        phase += 2 * math.pi * f / RATE
        s = 0.45 * math.sin(phase) + 0.2 * math.sin(2 * phase)
        s += 0.25 * noise(i, 3) * (t / dur)
        out.append(s * env(t, dur, 0.01, 0.1))
    return out


def idle():
    out = []
    for k, (f0, f1) in enumerate(((1500, 2300), (2300, 1700), (1800, 2600))):
        dur = 0.06
        phase = 0.0
        for i in range(int(RATE * dur)):
            t = i / RATE
            f = f0 + (f1 - f0) * t / dur
            phase += 2 * math.pi * f / RATE
            out.append(0.25 * math.sin(phase) * env(t, dur, 0.004, 0.02))
        out.extend([0.0] * int(RATE * 0.05))
    return out


def write(name, samples):
    path = OUT_DIR / f"{name}.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(
            struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32000)) for s in samples))
    print(f"wrote {path} ({len(samples) / RATE:.2f}s)")


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, fn in (("hum", hum), ("sight", sight), ("fire", fire),
                     ("pain", pain), ("death", death), ("idle", idle)):
        write(name, fn())
