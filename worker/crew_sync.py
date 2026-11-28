#!/usr/bin/env python3
"""Clip Crew <-> Command Center sync (runs on the owner's Mac with the Mac worker, every 5 min).

  push     every crew job in projects/*/crew whose board changed since the last push: review queue + storyboard
           JPEGs (max 900 px wide) -> POST /api/crew-sync
  pull     owner decisions made in the Command Center -> approve exactly those clips -> render -> post
           (live only when the owner ticked "post live", else a test run) -> report back "applied"
Uses the same ~/.takekash/engine.env key (TAKEKASH_TOKEN) as worker/mac_customer_job.py.

  python3 worker/crew_sync.py once
"""
import base64
import hashlib
import io
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SITE = os.environ.get("TAKEKASH_SITE", "https://takekash.netlify.app")
STATE = os.path.join(os.path.expanduser("~"), ".takekash", "crew_sync.json")


def key_expires(token):
    """ms epoch the Command Center key stops working (its signed body carries it), or None"""
    try:
        body = token.split(".")[0]
        return int(json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))["x"])
    except Exception:
        return None


def _api(body, token, site=SITE):
    req = urllib.request.Request(f"{site}/api/crew-sync", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                                          "User-Agent": "takekash-crew-sync"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def _jpeg(path, width=900):
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode()


def payload(job):
    import crew
    s = crew.summary(job)
    b = json.load(open(os.path.join(ROOT, "projects", job, "crew", "board.json")))
    why = {c["id"]: (c.get("judge") or {}).get("why", []) for c in b.get("clips", [])}
    board = {"status": s["status"], "source": b.get("source", ""), "tokens": s["tokens"],
             "clips": [{**{k: c[k] for k in ("id", "status", "score", "decision", "codes", "title", "archetype", "src", "error", "final")},
                        "why": why.get(c["id"], [])} for c in s["clips"]]}
    images = {}
    for c in s["clips"]:
        if c.get("storyboard") and os.path.exists(c["storyboard"]):
            try:
                images[c["id"]] = _jpeg(c["storyboard"])
            except Exception:
                pass
    return board, images


def _load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def push(token, site=SITE, root=ROOT):
    state, sent = _load_state(), []
    base = os.path.join(root, "projects")
    for job in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        bp = os.path.join(base, job, "crew", "board.json")
        if not os.path.exists(bp):
            continue
        h = hashlib.sha256(open(bp, "rb").read()).hexdigest()
        if state.get(job) == h:
            continue
        board, images = payload(job)
        _api({"action": "push", "job": job, "board": board, "images": images}, token, site)
        state[job] = h; sent.append(job)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(state, open(STATE, "w"))
    return sent


def apply(decision):
    from agents import orchestrator, poster
    job = decision["job"]; out = {"approved": [], "rendered": [], "errors": {}, "posted": 0, "live": bool(decision.get("post"))}
    try:
        out["approved"] = orchestrator.approve(job, only=decision["approve"])["clips"]
        r = orchestrator.render(job)
        out["rendered"] = [os.path.basename(x) for x in r["rendered"]]; out["errors"] = r["errors"]
        if out["rendered"]:
            out["posted"] = len(poster.post(job, live=bool(decision.get("post")))["posts"])
    except Exception as e:                        # noqa: BLE001 - reported to the Command Center
        out["errors"]["job"] = str(e)[:300]
    return out


def once():
    from worker.mac_customer_job import ENV_FILE, load_env
    load_env()
    token = os.environ.get("TAKEKASH_TOKEN")
    if not token:
        print(f"[crew-sync] not set up: add TAKEKASH_TOKEN to {ENV_FILE}"); return 2
    try:
        exp = key_expires(token)
        if exp and exp / 1000 - __import__("time").time() < 5 * 86400:
            print("[crew-sync] Mac key expires within 5 days: Command Center -> Copy Mac key, then re-save it")
        decisions = _api({"action": "pull", "keyExpires": exp}, token).get("decisions", [])
        for d in decisions:
            res = apply(d)
            _api({"action": "applied", "job": d["job"], "result": res}, token)
            print(f"[crew-sync] {d['job']}: approved {len(res['approved'])}, rendered {len(res['rendered'])}, errors {res['errors']}")
        sent = push(token)
        print(f"[crew-sync] pushed {len(sent)} job(s), applied {len(decisions)} decision(s)")
        return 0
    except urllib.error.HTTPError as e:
        print(f"[crew-sync] site refused the key (HTTP {e.code}): copy a fresh key from the Command Center"); return 3
    except urllib.error.URLError as e:
        print(f"[crew-sync] site unreachable: {e.reason}"); return 4


if __name__ == "__main__":
    sys.exit(once() if sys.argv[1:] == ["once"] else (print(__doc__) or 1))
