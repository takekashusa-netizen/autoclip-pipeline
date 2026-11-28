"""Clipper (worker agent): one task in, one planned vertical clip out.

Task from the Orchestrator (schemas.task). The worker
  1. cuts the exact window with ffmpeg and frames it 9:16 1080x1920 30 fps: framing 'speaker' follows the
     active face (studio.active_speaker, YuNet), else centre crop for landscape / blurred fill for narrow
  2. slices the source word timings into <clip>.words.json (shifted to clip time)
  3. writes captions/<clip>.srt (3-word cues, word-accurate timings)
  4. plans the tightened cut with studio.tighten.plan: cut list + storyboard, NOT rendered
Rendering happens only in render() after the owner approves the run."""
import json
import os
import sys

from studio import tighten
from studio.common import VIDEO_ENC, AUDIO_ENC, StudioError, ffmpeg, probe, write_srt

W, H = 1080, 1920
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))


def _frame(info):
    if info["width"] and info["width"] / max(1, info["height"]) > W / H + 0.01:      # wider than 9:16: centre crop
        return f"crop=ih*{W}/{H}:ih,scale={W}:{H},setsar=1,fps=30"
    return (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2[bg];"
            f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps=30")


def slice_words(words, a, b):
    return [{"start": round(w["start"] - a, 3), "end": round(w["end"] - a, 3), "word": w["word"]}
            for w in words if w["start"] >= a - 0.01 and w["end"] <= b + 0.01]


def cues(words, n=3):
    out = []
    for i in range(0, len(words), n):
        g = words[i:i + n]
        out.append({"start": g[0]["start"], "end": g[-1]["end"], "text": " ".join(w["word"].strip() for w in g)})
    return out


def caption_style():
    """libass scales SRT styles to a 384x288 script canvas; margins come from the Judge's safe-zone numbers,
    so captions sit above TikTok/Reels/Shorts bottom UI and clear of the right-side buttons"""
    from .judge import CAPTION_BOTTOM_PX, CAPTION_SIDE_PX
    mv, ms = round(CAPTION_BOTTOM_PX / H * 288), round(CAPTION_SIDE_PX / W * 384)
    return (f"FontName=Poppins Black,Fontsize=15,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,"
            f"BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV={mv},MarginL={ms},MarginR={ms}")


def _speaker_crop(source, a, b, info, clip):
    """talking heads: cut the window at source framing, then let studio.active_speaker follow whoever talks"""
    from studio import active_speaker
    raw = clip.replace(".mp4", ".src.mp4")
    try:
        ffmpeg(["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", source, "-map", "0:v:0"] +
               (["-map", "0:a:0"] + AUDIO_ENC if info["has_audio"] else []) + VIDEO_ENC, raw)
        tmp = clip.replace(".mp4", ".spk.mp4")
        active_speaker.make(raw, tmp)
        ffmpeg(["-i", tmp, "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps=30",
                "-c:a", "copy"] + VIDEO_ENC, clip)
        os.remove(tmp)
        return True
    except Exception:
        return False
    finally:
        if os.path.exists(raw):
            os.remove(raw)


def run(task, source, words, out_dir):
    cid = task["id"]; a, b = float(task["src_in"]), float(task["src_out"])
    info = probe(source)
    if b <= a or a < 0 or b > info["duration"] + 0.05:
        raise StudioError(f"{cid}: window {a:.2f}-{b:.2f}s outside the source (0-{info['duration']:.2f}s)")
    os.makedirs(os.path.join(out_dir, "captions"), exist_ok=True)
    clip = os.path.join(out_dir, f"{cid}.mp4")
    framing = task.get("instructions", {}).get("framing", "center")
    landscape = info["width"] > info["height"]
    done = framing == "speaker" and landscape and _speaker_crop(source, a, b, info, clip)
    if not done:
        vf = _frame(info)
        flt = ["-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]"] if "split" in vf else ["-vf", vf, "-map", "0:v:0"]
        ffmpeg(["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", source] + flt +
               (["-map", "0:a:0"] + AUDIO_ENC if info["has_audio"] else []) + VIDEO_ENC, clip)
    ws = slice_words(words, a, b)
    json.dump(ws, open(os.path.join(out_dir, f"{cid}.words.json"), "w"))
    srt = os.path.join(out_dir, "captions", f"{cid}.srt")
    if ws:
        write_srt(cues(ws), srt)
    res = {"id": cid, "clip": clip, "src_in": a, "src_out": b, "duration": probe(clip)["duration"],
           "words": len(ws), "srt": srt if ws else None, "instructions": task.get("instructions", {}),
           "framing": "speaker" if done else "center", "energy_x": task.get("energy_x", 0)}
    if ws:
        cl = tighten.plan(clip, out_dir, words=ws, hook=task.get("instructions", {}).get("cold_open", True))
        res.update(cutlist=cl["cutlist"], storyboard=cl["storyboard"], hook=(cl.get("hook") or {}).get("text"),
                   stats=cl["stats"])
    from .schemas import clip_result
    return clip_result(res)


def _remap(words, shots):
    """word timings in the rendered (tightened) clip: each kept word moves with its shot"""
    out = []
    for s in shots:
        for w in words:
            if w["start"] >= s["src_in"] - 0.01 and w["end"] <= s["src_out"] + 0.01:
                d = s["out_in"] - s["src_in"]
                out.append({"start": round(w["start"] + d, 3), "end": round(w["end"] + d, 3), "word": w["word"]})
    return out


def render(entry, final_dir):
    """approved clip -> tightened cut -> burned captions -> 'Made by TakeKash' -> thumbnail"""
    from studio import made_by
    from studio.common import font
    os.makedirs(final_dir, exist_ok=True)
    cid = entry["id"]; work = os.path.join(final_dir, f"{cid}.tight.mp4")
    if entry.get("cutlist"):
        tighten.render(entry["cutlist"], work)                       # refuses if the cut list changed after approval
        cl = json.load(open(entry["cutlist"]))
        words = _remap(json.load(open(os.path.splitext(entry["clip"])[0] + ".words.json")), cl["shots"])
    else:
        work, words = entry["clip"], []
    cur = work
    if words and os.environ.get("CREW_KEEP_PROFANITY") != "1":           # brand-safe: bleep what the Judge counted
        from content_filter import _PATTERN
        if any(_PATTERN.search(w["word"]) for w in words):
            from studio import brand_safe
            bs = os.path.join(final_dir, f"{cid}.bs.mp4")
            if brand_safe.make(cur, bs, mode="bleep", check_music=False, words=words).get("out"):
                if cur != entry["clip"] and os.path.exists(cur):
                    os.remove(cur)
                cur = bs
    if words and os.environ.get("CREW_NO_CAPTIONS") != "1":
        from content_filter import clean_text
        srt = os.path.join(final_dir, f"{cid}.srt")
        write_srt([{**c, "text": clean_text(c["text"])} for c in cues(words)], srt)
        style = caption_style()
        fdir = os.path.dirname(font("Black"))
        cap = os.path.join(final_dir, f"{cid}.cap.mp4")
        q = lambda p: p.replace("'", "")                              # paths go inside '...' quoting
        if "'" in srt + fdir:
            raise StudioError("caption path contains a quote")
        ffmpeg(["-i", cur, "-vf", f"subtitles=filename='{q(srt)}':fontsdir='{q(fdir)}':force_style='{style}'",
                "-c:a", "copy"] + VIDEO_ENC, cap)
        cur = cap
    final = os.path.join(final_dir, f"{cid}.final.mp4")
    if os.environ.get("STUDIO_NO_MARK") == "1":
        os.replace(cur, final)
    else:
        made_by.make(cur, final)
    for tmp in {work, cur, os.path.join(final_dir, f"{cid}.bs.mp4")} - {entry["clip"], final}:
        if os.path.exists(tmp):
            os.remove(tmp)
    thumb = None
    try:
        from studio import thumbs_titles
        thumb = thumbs_titles.make(final, os.path.join(final_dir, "thumbs"), headline=entry.get("title"))
    except Exception:
        pass
    return {"id": cid, "final": final, "duration": probe(final)["duration"], "thumb": thumb}
