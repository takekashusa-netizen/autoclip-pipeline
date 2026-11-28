"""Signal fusion: what the transcript alone can't see.

  energy   0.25 s RMS envelope of the whole source; spikes = windows > 1.8x the source median
           (shouting, laughter, a crowd, a kill) — they boost windows and become [ENERGY SPIKE] tags
  pauses   gaps between words >= 0.6 s — clean cut points and [PAUSE 1.8s] tags
  scenes   shot changes from ffmpeg scene detection on a 2 fps / 320 px proxy (score > 0.35); a cut
           that would land inside 0.4 s after a shot change is moved onto the change (no half-transitions)
All deterministic; the lead model only ever reads these as tags, it never computes times itself."""
import re

from studio.common import read_audio_mono, rms_envelope

HOP = 0.25
SPIKE = 1.8
PAUSE = 0.6
SR = 4000


def energy(source):
    import numpy as np
    env = rms_envelope(read_audio_mono(source, SR), SR, HOP)       # 4 kHz: a 3 h VOD stays ~170 MB in memory
    med = float(np.median(env)) + 1e-9 if len(env) else 1.0
    spikes, i = [], 0
    while i < len(env):
        if env[i] > med * SPIKE:
            j = i
            while j + 1 < len(env) and env[j + 1] > med * SPIKE:
                j += 1
            spikes.append({"t": round(i * HOP, 2), "end": round((j + 1) * HOP, 2), "x": round(float(env[i:j + 1].max()) / med, 2)})
            i = j + 1
        else:
            i += 1
    return {"env": env, "median": med, "spikes": spikes}


def loudness(en, sents):
    """per-sentence loudness bonus (tighten's rule: >1.6x median +2, >1.2x +1) from the one shared envelope,
    so a long VOD's audio is decoded once"""
    env, med = en.get("env"), en.get("median", 1.0)
    if env is None or not len(env):
        return [None] * len(sents)
    out = []
    for s in sents:
        seg = env[int(s["start"] / HOP): max(int(s["start"] / HOP) + 1, int(s["end"] / HOP))]
        r = float(seg.mean()) / med if len(seg) else 1.0
        out.append(2 if r > 1.6 else 1 if r > 1.2 else 0)
    return out


def pauses(words):
    return [{"t": round(a["end"], 3), "len": round(b["start"] - a["end"], 2)}
            for a, b in zip(words, words[1:]) if b["start"] - a["end"] >= PAUSE]


def scenes_from_log(log):
    return [round(float(m), 2) for m in re.findall(r"pts_time:([\d.]+)", log)]


def scenes(source, thresh=0.35, duration=None):
    """long sources (> 30 min) decode keyframes only: minutes instead of hours on a 3 h VOD"""
    import subprocess
    fast = ["-skip_frame", "nokey"] if (duration or 0) > 1800 else []
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats"] + fast + ["-i", source, "-an", "-vf",
                            f"fps=2,scale=320:-2,select='gt(scene,{thresh})',showinfo", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
        return scenes_from_log(r.stderr)
    except Exception:
        return []


def snap_to_scene(t, cuts, window=0.4):
    for c in cuts:
        if 0 < t - c <= window:
            return c
    return t


def spike_in(spikes, a, b):
    return max([s["x"] for s in spikes if a <= s["t"] <= b] or [0])


def tagged_excerpt(sents, spikes, ps, a, b, limit=420):
    """transcript slice with [ENERGY SPIKE] / [PAUSE n s] tags, for the lead model"""
    ev = [(s["t"], f"[ENERGY SPIKE x{s['x']}]") for s in spikes if a <= s["t"] <= b]
    ev += [(p["t"], f"[PAUSE {p['len']}s]") for p in ps if a <= p["t"] <= b and p["len"] >= 1.0]
    ev += [(s["start"], s["text"]) for s in sents if a <= s["start"] <= b]
    return " ".join(x for _, x in sorted(ev))[:limit]
