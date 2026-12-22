#!/usr/bin/env python3
"""soundboard.py - one searchable library for every free sound you collect.

  python3 lib/soundboard.py import PACK_OR_FOLDER ...   add sounds (.tgz/.zip packs, folders, files)
        [--license CC0-1.0]  [--category funny]  [--budget 150]
  python3 lib/soundboard.py stats                       counts per category and license
  python3 lib/soundboard.py cats                        list categories
  python3 lib/soundboard.py list [--cat X] [--tag Y] [--max-len 1.5] [--limit 40]
  python3 lib/soundboard.py search WORDS...             search names, tags and descriptions
  python3 lib/soundboard.py pick WORDS...               print the path of one random match

Everything lands in soundboard/<category>/<name>.wav (44.1 kHz stereo, silence trimmed,
loudness-matched) with a searchable soundboard/index.json that records where each
sound came from and its license. Import is resumable: if it stops (time budget), run it again.

Only import sounds you are allowed to use: CC0 / royalty-free for commercial use, or your own.
Sounds ripped from memes, songs, TV or games can get a Content ID claim and cost you monetization.
"""
import argparse, json, os, random, re, shutil, subprocess, sys, tarfile, tempfile, time, zipfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "soundboard")
ROOT = os.path.normpath(ROOT)
INDEX = os.path.join(ROOT, "index.json")
AUDIO = (".wav", ".mp3", ".ogg", ".flac", ".aiff", ".aif", ".m4a")


def load():
    try:
        return json.load(open(INDEX))
    except (OSError, ValueError):
        return {"sounds": []}


def save(db):
    os.makedirs(ROOT, exist_ok=True)
    tmp = INDEX + ".tmp"
    json.dump(db, open(tmp, "w"), indent=1)
    os.replace(tmp, INDEX)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "sound"


def dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        return round(float(r.stdout.strip()), 3)
    except ValueError:
        return 0.0


def unpack(src, work):
    """Return a folder holding the files of a pack, folder or single file."""
    if os.path.isdir(src):
        return src
    low = src.lower()
    d = os.path.join(work, slug(os.path.basename(src)))
    os.makedirs(d, exist_ok=True)
    if low.endswith((".tgz", ".tar.gz", ".tar")):
        with tarfile.open(src) as t:
            t.extractall(d)
    elif low.endswith(".zip"):
        with zipfile.ZipFile(src) as z:
            z.extractall(d)
    elif low.endswith(AUDIO):
        shutil.copy(src, d)
    else:
        raise SystemExit("I don't know how to read '%s' (use a folder, .tgz, .zip or an audio file)." % src)
    return d


def find_license(root, given):
    if given:
        return given
    for dp, _, fs in os.walk(root):
        for f in fs:
            if f.upper().startswith("LICENSE") or f.upper().startswith("UPSTREAM"):
                try:
                    txt = open(os.path.join(dp, f), errors="ignore").read(4000)
                except OSError:
                    continue
                if "CC0" in txt or "Creative Commons Zero" in txt or "public domain" in txt.lower():
                    return "CC0-1.0"
    return "user-provided"


def rich_meta(root):
    """Read a sounds.json style catalog (id/name/category/file/tags/description) if the pack has one."""
    out = {}
    for dp, _, fs in os.walk(root):
        if "sounds.json" in fs:
            try:
                d = json.load(open(os.path.join(dp, "sounds.json")))
            except (OSError, ValueError):
                continue
            items = d if isinstance(d, list) else d.get("sounds", [])
            for it in items:
                if isinstance(it, dict) and it.get("file"):
                    out[os.path.normpath(os.path.join(dp, it["file"]))] = it
    return out


def convert(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".part.wav"
    af = ("silenceremove=start_periods=1:start_threshold=-55dB:start_silence=0.01,"
          "areverse,silenceremove=start_periods=1:start_threshold=-55dB:start_silence=0.03,areverse,"
          "loudnorm=I=-18:TP=-2:LRA=7,aresample=44100,aformat=channel_layouts=stereo")
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src, "-af", af, "-ar", "44100", tmp])
    if r.returncode != 0 or not os.path.exists(tmp):
        return False
    os.replace(tmp, dst)
    return True


def cmd_import(a):
    db = load()
    have = {s["id"] for s in db["sounds"]}
    t0 = time.time()
    added = skipped = failed = 0
    stop = False
    with tempfile.TemporaryDirectory() as work:
        for src in a.src:
            if not os.path.exists(src):
                print("can't find", src)
                continue
            root = unpack(src, work)
            lic = find_license(root, a.license)
            meta = rich_meta(root)
            pack = slug(re.sub(r"\.(tgz|tar\.gz|zip)$", "", os.path.basename(src.rstrip("/")), flags=re.I))
            files = []
            for dp, _, fs in os.walk(root):
                for f in fs:
                    if f.lower().endswith(AUDIO):
                        files.append(os.path.join(dp, f))
            files.sort()
            # prefer ogg/flac duplicates only once: skip a file if same stem+folder exists as mp3
            seen = set()
            uniq = []
            for f in files:
                key = os.path.splitext(f)[0]
                if key in seen:
                    continue
                seen.add(key)
                uniq.append(f)
            for f in uniq:
                m = meta.get(os.path.normpath(f), {})
                cat = slug(a.category or m.get("category") or os.path.basename(os.path.dirname(f)) or "misc")
                name = slug(m.get("id") or os.path.splitext(os.path.basename(f))[0])
                sid = "%s/%s/%s" % (pack, cat, name)
                if sid in have:
                    skipped += 1
                    continue
                if time.time() - t0 > a.budget:
                    stop = True
                    break
                dst = os.path.join(ROOT, cat, "%s__%s.wav" % (pack, name))
                if not os.path.exists(dst) and not convert(f, dst):
                    failed += 1
                    continue
                tags = set(m.get("tags") or []) | set(name.split("-")) | {cat}
                db["sounds"].append({
                    "id": sid, "name": m.get("name") or name.replace("-", " "), "category": cat,
                    "file": os.path.relpath(dst, ROOT), "duration": dur(dst), "tags": sorted(tags),
                    "description": m.get("description", ""), "pack": pack, "license": lic})
                have.add(sid)
                added += 1
                if added % 50 == 0:
                    save(db)
                    print("  ...%d added" % added)
            if stop:
                break
    save(db)
    print("added %d, already had %d, failed %d. Library now has %d sounds." % (added, skipped, failed, len(db["sounds"])))
    if stop:
        print("Time budget reached. Run the same command again to continue.")


def match(db, cat=None, tag=None, max_len=None, min_len=None, words=None):
    out = []
    ws = [w.lower() for w in (words or [])]
    for s in db["sounds"]:
        if cat and s["category"] not in [c.strip() for c in cat.split(",")]:
            continue
        if tag and tag.lower() not in s["tags"]:
            continue
        if max_len and s["duration"] > max_len:
            continue
        if min_len and s["duration"] < min_len:
            continue
        hay = " ".join([s["name"], s["category"], s["description"]] + s["tags"]).lower()
        if all(w in hay for w in ws):
            out.append(s)
    return out


def path_of(s):
    return os.path.join(ROOT, s["file"])


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import")
    i.add_argument("src", nargs="+")
    i.add_argument("--license", default=None)
    i.add_argument("--category", default=None)
    i.add_argument("--budget", type=float, default=150)
    sub.add_parser("stats")
    sub.add_parser("cats")
    l = sub.add_parser("list")
    l.add_argument("--cat")
    l.add_argument("--tag")
    l.add_argument("--max-len", type=float)
    l.add_argument("--limit", type=int, default=40)
    s = sub.add_parser("search")
    s.add_argument("words", nargs="+")
    p = sub.add_parser("pick")
    p.add_argument("words", nargs="*")
    p.add_argument("--max-len", type=float)
    a = ap.parse_args()
    if a.cmd == "import":
        return cmd_import(a)
    db = load()
    if a.cmd == "stats":
        from collections import Counter
        print("total", len(db["sounds"]))
        for k, v in Counter(x["category"] for x in db["sounds"]).most_common():
            print("  %-22s %d" % (k, v))
        print("licenses:", dict(Counter(x["license"] for x in db["sounds"])))
    elif a.cmd == "cats":
        print(", ".join(sorted({x["category"] for x in db["sounds"]})))
    elif a.cmd == "list":
        for x in match(db, a.cat, a.tag, a.max_len)[: a.limit]:
            print("%-40s %-18s %.2fs  %s" % (x["name"][:40], x["category"], x["duration"], x["file"]))
    elif a.cmd == "search":
        for x in match(db, words=a.words)[:60]:
            print("%-40s %-18s %.2fs  %s" % (x["name"][:40], x["category"], x["duration"], x["file"]))
    elif a.cmd == "pick":
        m = match(db, words=a.words, max_len=a.max_len)
        if not m:
            raise SystemExit("nothing matches")
        print(path_of(random.choice(m)))


if __name__ == "__main__":
    main()
