"""Cloud A/B test of the commercial dubbing engine (Qwen3-TTS) on the owner's real voice.

Runs on a GitHub runner (CPU only, like the owner's Intel Macs), so no Mac is needed:
  1. finds the newest past stream on the owner's Twitch (falls back to Kick),
  2. pulls a 2-minute audio window and picks the cleanest ~8 s of speech with faster-whisper,
  3. clones that voice into Spanish, Portuguese and French lines via lib/ai_stack/dubbing.py,
  4. writes dub_test/{ref,es,pt,fr}.wav, ref.txt and timing.txt.

Usage: python scripts/dub_test_ci.py [out_dir]
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OUT = sys.argv[1] if len(sys.argv) > 1 else "dub_test"
CHANNELS = [c for c in os.environ.get("DUB_TEST_CHANNELS", ",".join([
    "https://www.twitch.tv/takekashgaming/videos?filter=archives",
    "https://www.twitch.tv/gtaxzombies/videos?filter=archives",
    "https://kick.com/gtaxzombies/videos",
])).split(",") if c.strip()]
START = int(os.environ.get("DUB_TEST_START", "300"))   # seconds into the stream (past the intro)
LINES = {
    "es": "Esta jugada fue increíble, mira cómo gané la pelea final.",
    "pt": "Essa jogada foi insana, olha como eu venci a luta final.",
    "fr": "Cette action était incroyable, regarde comment j'ai gagné le dernier combat.",
}


def sh(*a, **kw):
    return subprocess.run(a, check=True, text=True, capture_output=True, **kw).stdout


def recent_streams(n=6):
    """Newest past streams first, from the first channel that lists any."""
    for ch in CHANNELS:
        try:
            urls = [u for u in sh("yt-dlp", "--flat-playlist", "-I", f"1:{n}", "--print", "url", ch).split() if u.startswith("http")]
            if urls:
                return urls
        except subprocess.CalledProcessError as e:
            print(f"skip {ch}: {e.stderr.strip()[-200:]}", flush=True)
    raise SystemExit("No past stream found on the owner's channels")


def best_window(wav):
    """Longest run of speech segments up to ~10 s, with its transcript (for in-context cloning)."""
    import soundfile as sf
    from faster_whisper import WhisperModel
    audio, _ = sf.read(wav, dtype="float32")  # 16 kHz mono from ffmpeg; skips faster-whisper's PyAV decoder,
    # which breaks against the PyAV version qwen-tts pulls in (open() got 'metadata_errors')
    segs = list(WhisperModel("tiny", device="cpu", compute_type="int8").transcribe(audio, vad_filter=True)[0])
    best = None
    for i in range(len(segs)):
        j, text = i, []
        while j < len(segs) and segs[j].end - segs[i].start <= 10.5:
            text.append(segs[j].text.strip())
            j += 1
        if j == i:
            continue
        dur = segs[j - 1].end - segs[i].start
        if dur >= 4 and (best is None or dur > best[1] - best[0]):
            best = (segs[i].start, segs[j - 1].end, " ".join(text))
    return best


def main():
    os.makedirs(OUT, exist_ok=True)
    win, found, src, START_USED = os.path.join(OUT, "window.wav"), None, None, 0
    offsets = [START] + [o for o in range(60, 3600, 300) if o != START]
    for src in recent_streams():
        print("stream:", src, flush=True)
        for start in offsets:
            for f in os.listdir(OUT):
                if f.startswith("window."):
                    os.remove(os.path.join(OUT, f))
            try:
                sh("yt-dlp", "-q", "-f", "audio_only/bestaudio/worst", "--download-sections", f"*{start}-{start + 120}",
                   "-o", os.path.join(OUT, "window.%(ext)s"), "--force-overwrites", src)
            except subprocess.CalledProcessError as e:
                print(f"  {start}s: download failed ({e.stderr.strip()[-120:]})", flush=True)
                break
            got = [f for f in os.listdir(OUT) if f.startswith("window.") and not f.endswith((".part", ".wav"))]
            if not got or os.path.getsize(os.path.join(OUT, got[0])) < 50_000:
                print(f"  {start}s: past the end of this stream", flush=True)
                break
            sh("ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(OUT, got[0]), "-ac", "1", "-ar", "16000", win)
            found = best_window(win)
            if found:
                START_USED = start
                break
            print(f"  {start}s: no clean stretch of speech", flush=True)
        if found:
            break
    if not found:
        raise SystemExit("No clean stretch of the owner talking found in the recent streams")
    s, e, text = found
    ref = os.path.join(OUT, "ref.wav")
    sh("ffmpeg", "-y", "-loglevel", "error", "-ss", f"{s:.2f}", "-to", f"{e:.2f}", "-i", win, "-ac", "1", "-ar", "24000", ref)
    open(os.path.join(OUT, "ref.txt"), "w").write(f"{src} @ {START_USED + s:.1f}-{START_USED + e:.1f}s\n{text}\n")
    print(f"reference {e - s:.1f}s: {text}", flush=True)

    os.environ["DUB_ENGINE"] = "qwen3"
    import soundfile as sf
    from lib.ai_stack import dubbing
    log, t_load = [], time.time()
    dubbing._load_qwen3()
    log.append(f"model load: {time.time() - t_load:.1f}s (cpu, {os.cpu_count()} cores)")
    for lang, line in LINES.items():
        t = time.time()
        p = dubbing.synthesize(line, ref, lang, os.path.join(OUT, f"{lang}.wav"), ref_text=text)
        dt = time.time() - t
        if p:
            dur = sf.info(p).duration
            log.append(f"{lang}: {dt:.1f}s to make {dur:.1f}s of audio (x{dt / dur:.1f} real time)")
        else:
            log.append(f"{lang}: FAILED (fell back), see job log")
        print(log[-1], flush=True)
    open(os.path.join(OUT, "timing.txt"), "w").write("\n".join(log) + "\n")
    for f in os.listdir(OUT):
        if f.startswith("window."):
            os.remove(os.path.join(OUT, f))
    if any("FAILED" in l for l in log):
        sys.exit(1)


if __name__ == "__main__":
    main()
