#!/usr/bin/env python3
"""fx_sounds.py [OUTDIR=sfx]: synthesizes TakeKash's own sound-effect pack (original sounds, no samples, nothing copyrighted).
airhorn, bassdrop, boom, impact, whoosh, riser, scratch, ding, glitch, coin, stinger. 44.1 kHz mono 16-bit WAV. Needs numpy."""
import os, sys, wave
import numpy as np
SR = 44100
def t(d): return np.arange(int(SR * d)) / SR
def env(n, a=0.005, r=0.1):
    e = np.ones(n); na, nr = int(SR * a), int(SR * r)
    if na: e[:na] = np.linspace(0, 1, na)
    if nr: e[-nr:] *= np.linspace(1, 0, nr)
    return e
def norm(x, peak=0.89): return x / (np.max(np.abs(x)) + 1e-9) * peak
def lp(x, k):  # simple moving-average low-pass
    k = max(1, int(k)); return np.convolve(x, np.ones(k) / k, mode="same")
def saw(f, tt): return 2 * ((f * tt) % 1) - 1
rng = np.random.default_rng(7)

def airhorn():
    out = np.zeros(int(SR * 1.9))
    for start, dur in [(0.0, 0.45), (0.55, 0.45), (1.1, 0.75)]:
        tt = t(dur); f = 440 * (1 + 0.02 * np.sin(2 * np.pi * 6 * tt)) * (1 - 0.04 * np.exp(-tt * 20))
        ph = 2 * np.pi * np.cumsum(f) / SR
        x = sum(np.sign(np.sin(ph * k)) * (1 / k) for k in (1, 1.5, 2, 3)) + 0.4 * rng.standard_normal(len(tt)) * 0.1
        i = int(start * SR); out[i:i + len(tt)] += x * env(len(tt), 0.01, 0.12)
    return norm(lp(out, 2))
def bassdrop():
    tt = t(1.6); f = 150 * np.exp(-tt * 2.2) + 32; ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-tt * 0.9) + 0.25 * np.sin(2 * ph); x[:300] += rng.standard_normal(300) * 0.6
    return norm(x * env(len(tt), 0.002, 0.25))
def boom():
    tt = t(1.4); f = 90 * np.exp(-tt * 6) + 38; ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.exp(-tt * 2.6) + 0.5 * lp(rng.standard_normal(len(tt)), 40) * np.exp(-tt * 9)
    return norm(np.tanh(x * 2.2) * env(len(tt), 0.001, 0.2))
def impact():
    tt = t(0.9); x = np.sin(2 * np.pi * 55 * tt * np.exp(-tt * 1.2)) * np.exp(-tt * 6) + 0.9 * rng.standard_normal(len(tt)) * np.exp(-tt * 40)
    return norm(np.tanh(x * 1.8) * env(len(tt), 0.0008, 0.1))
def whoosh():
    tt = t(0.8); n = rng.standard_normal(len(tt)); sw = np.sin(np.pi * tt / 0.8) ** 2
    x = lp(n, 3) - lp(n, 40); return norm(x * sw * env(len(tt), 0.05, 0.2))
def riser():
    tt = t(2.2); f = 200 + 2200 * (tt / 2.2) ** 2; ph = 2 * np.pi * np.cumsum(f) / SR
    x = (np.sin(ph) + 0.5 * saw(f * 0.5, tt) * 0.4 + 0.6 * (lp(rng.standard_normal(len(tt)), 2) - lp(rng.standard_normal(len(tt)), 30))) * (tt / 2.2) ** 1.6
    return norm(x * env(len(tt), 0.01, 0.03))
def scratch():
    tt = t(0.55); f = 300 + 900 * np.sin(2 * np.pi * 3.5 * tt) ; ph = 2 * np.pi * np.cumsum(np.abs(f)) / SR
    x = (saw(np.abs(f) * 1.0, tt) * 0.6 + rng.standard_normal(len(tt)) * 0.35) * np.abs(np.sin(2 * np.pi * 3.5 * tt)) ** 0.5
    return norm(lp(x, 2) * env(len(tt), 0.01, 0.1))
def ding():
    tt = t(1.5); x = sum(a * np.sin(2 * np.pi * f * tt) * np.exp(-tt * d) for f, a, d in [(1320, 1, 3), (1760, .6, 4), (2640, .35, 6), (3960, .2, 9)])
    return norm(x * env(len(tt), 0.001, 0.2))
def glitch():
    base = np.sign(np.sin(2 * np.pi * 220 * t(0.6)) * np.sin(2 * np.pi * 7 * t(0.6)))
    x = np.concatenate([np.tile(base[: int(SR * 0.04 * k)], 2) for k in (1, 2, 1, 3, 1)])
    x = np.round(x * 4) / 4; return norm(x * env(len(x), 0.002, 0.05))
def coin():
    out = np.zeros(int(SR * 0.7))
    for s, f in [(0, 1568), (0.09, 2093)]:
        tt = t(0.6 if s else 0.09); x = np.sin(2 * np.pi * f * tt) * np.exp(-tt * (9 if s else 40)) + 0.3 * np.sin(2 * np.pi * f * 2 * tt) * np.exp(-tt * 14)
        i = int(s * SR); out[i:i + len(x)] += x
    return norm(out)
def stinger():
    parts = [boom() * 0.9, np.pad(riser()[: SR // 2] * 0.0, (0, 0))]
    b = boom(); h = airhorn()[: int(SR * 0.7)]; out = np.zeros(max(len(b), len(h)));
    out[: len(b)] += b; out[: len(h)] += h * 0.45; return norm(out)

PACK = dict(airhorn=airhorn, bassdrop=bassdrop, boom=boom, impact=impact, whoosh=whoosh, riser=riser, scratch=scratch, ding=ding, glitch=glitch, coin=coin, stinger=stinger)
def write(path, x):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
def main(out="sfx"):
    os.makedirs(out, exist_ok=True)
    for name, fn in PACK.items(): write(os.path.join(out, name + ".wav"), fn())
    print("sound pack: %d sounds in %s: %s" % (len(PACK), out, ", ".join(PACK)))
if __name__ == "__main__": main(sys.argv[1] if len(sys.argv) > 1 else "sfx")
