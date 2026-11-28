"""Shared blackboard: one JSON file per run that every agent reads and writes."""
import hashlib
import json
import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOCK = threading.Lock()


def crew_dir(job):
    return os.path.join(ROOT, "projects", job, "crew")


class Board:
    def __init__(self, job):
        self.job = job
        self.dir = crew_dir(job)
        self.path = os.path.join(self.dir, "board.json")
        os.makedirs(self.dir, exist_ok=True)
        self.data = json.load(open(self.path)) if os.path.exists(self.path) else \
            {"job": job, "status": "new", "created": time.time(), "log": [], "clips": []}

    def log(self, agent, msg, **extra):
        if os.environ.get("CREW_QUIET") != "1":               # live progress in the terminal (stdout stays JSON)
            print(f"[{time.strftime('%H:%M:%S')}] {agent}: {msg}", file=sys.stderr, flush=True)
        with _LOCK:
            self.data["log"].append({"t": round(time.time(), 2), "agent": agent, "msg": msg, **extra})
        return self

    def set(self, **kw):
        with _LOCK:
            self.data.update(kw)
        return self

    def clip(self, cid):
        return next((c for c in self.data["clips"] if c["id"] == cid), None)

    def save(self):
        with _LOCK:
            tmp = self.path + ".tmp"
            json.dump(self.data, open(tmp, "w"), indent=1, default=str)
            os.replace(tmp, self.path)
        return self.path


def fingerprint(cutlist_path):
    cl = json.load(open(cutlist_path))
    return hashlib.sha256(json.dumps(cl["shots"], sort_keys=True).encode()).hexdigest()[:16]
