# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# gen_dumbdumb_sound.py -- generate the Dumb Dumb Gun's firing sound,
# baseq2/sound/weapons/dumbdumb.wav: a quick rising "bwip" into a wobbly
# cartoon "boing" that sags in pitch as it dies. 22050 Hz, 16-bit mono.
# Played by the client for MZ_BLASTER2 (cl_fx.c), which only this weapon
# sends.
#
# Author: Len Mudgett

import math
import struct
import wave

from q2gen import ROOT

RATE = 22050
OUT = ROOT / "baseq2" / "sound" / "weapons" / "dumbdumb.wav"


def synth():
    n = int(RATE * 0.55)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / RATE
        if t < 0.09:
            # bwip: fast exponential sweep up, slightly squared-off tone
            u = t / 0.09
            f = 260.0 * (4.0 ** u)
            amp = 0.55 * min(1.0, t / 0.005)
            shape = 2.2
        else:
            # boing: wide vibrato that slows and narrows, pitch sagging
            u = (t - 0.09) / 0.46
            wob_rate = 17.0 - 7.0 * u
            wob_depth = 0.32 * (1.0 - 0.6 * u)
            base = 330.0 * (1.0 - 0.35 * u)
            f = base * (1.0 + wob_depth * math.sin(2.0 * math.pi * wob_rate * t))
            amp = 0.6 * math.exp(-4.2 * u) * min(1.0, (t - 0.09) / 0.004 + 0.6)
            shape = 1.6
        phase += 2.0 * math.pi * f / RATE
        s = math.tanh(shape * math.sin(phase)) / math.tanh(shape)
        s += 0.25 * math.sin(2.0 * phase)               # a little nasal buzz
        out.append(amp * s / 1.25)
    # tail fade so the sample never clicks off
    fade = int(RATE * 0.02)
    for k in range(fade):
        out[n - fade + k] *= 1.0 - k / fade
    return out


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    samples = synth()
    with wave.open(str(OUT), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32000))
                               for s in samples))
    print(f"wrote {OUT} ({len(samples)} samples, {len(samples) / RATE:.2f}s)")
