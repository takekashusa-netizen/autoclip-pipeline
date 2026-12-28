#!/usr/bin/env python3
"""lib/archive_schedule_errors.py -- move errored entries out of publish_schedule.json so the old scheduler stops retrying them.
Errored entries go to publish_schedule.archive.json (appended, nothing is lost). Safe to run repeatedly."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q = os.path.join(ROOT, "publish_schedule.json")
A = os.path.join(ROOT, "publish_schedule.archive.json")


def main():
    if not os.path.exists(Q):
        print("no publish_schedule.json, nothing to do")
        return
    q = json.load(open(Q))
    keep = [e for e in q if e.get("status") != "error"]
    gone = [e for e in q if e.get("status") == "error"]
    if gone:
        old = json.load(open(A)) if os.path.exists(A) else []
        json.dump(old + gone, open(A, "w"), indent=2)
        json.dump(keep, open(Q, "w"), indent=2)
    print(f"archived {len(gone)} errored entries, {len(keep)} kept")


if __name__ == "__main__":
    main()
