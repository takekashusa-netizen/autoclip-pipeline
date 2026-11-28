"""Accountant: what happened after posting, and what the crew learns from it (the data flywheel).

Inputs, joined per post by title (posts.json carries clip, archetype, prompt_version, judge score):
  - YouTube stats in yt_video_stats.json (views)
  - an optional metrics file from any source (a Supermetrics/analytics export): {title: {views, hold_3s,
    avg_pct_viewed, shares, ctr}} — retention beats raw views when present
  - the owner's approve/reject labels in data/crew_labels.jsonl
Outputs:
  projects/<job>/crew/report.json   per-post rows with post age (24 h / 7 d snapshots kept), totals,
                                    tokens per approved clip, judge-score vs performance
  data/crew_learning.json           features + topics + archetypes -> weights in -2..+2 (log ratio of a
                                    group's performance to the average, shrunk by sample size, blended 60/40
                                    with the old weight), and the top performers as few-shot examples for the lead
"""
import json
import math
import os
import time

from .board import ROOT, Board
from .scout import LEARN, learned


def _views_by_title():
    out = {}
    try:
        for v in json.load(open(os.path.join(ROOT, "yt_video_stats.json"))):
            out[v.get("title", "").strip().lower()] = {"views": int(v.get("views") or 0)}
    except Exception:
        pass
    return out


def perf(m):
    """one number per post: views, scaled by retention when the platform gives it"""
    v = float(m.get("views") or 0)
    ret = m.get("avg_pct_viewed") or m.get("hold_3s")
    if ret is not None:
        r = float(ret); r = r / 100 if r > 1 else r
        v *= 0.5 + r
    return v + 20 * float(m.get("shares") or 0)


def _weights(groups, overall):
    w = {}
    for k, vals in groups.items():
        if vals and overall > 0:
            avg = sum(vals) / len(vals); shrink = len(vals) / (len(vals) + 3)    # one lucky clip can't swing the crew
            w[k] = round(max(-2.0, min(2.0, math.log((avg + 1) / (overall + 1), 2) * shrink)), 2)
    return w


def _labels():
    p = os.path.join(ROOT, "data", "crew_labels.jsonl")
    if not os.path.exists(p):
        return []
    return [json.loads(x) for x in open(p) if x.strip()]


def report(job, metrics=None):
    from .orchestrator import tokens
    b = Board(job)
    pp = os.path.join(b.dir, "posts.json")
    posts = json.load(open(pp)) if os.path.exists(pp) else []
    m_all = _views_by_title()
    for k, v in (metrics or {}).items():
        m_all[k.strip().lower()] = {**m_all.get(k.strip().lower(), {}), **v}
    rows, feats, topics, arch = [], {}, {}, {}
    now = time.time()
    for p in posts:
        m = m_all.get(p["title"].strip().lower())
        c = b.clip(p["clip"]) or {}
        score = perf(m) if m else None
        rows.append({"clip": p["clip"], "platform": p["platform"], "title": p["title"], "metrics": m, "perf": score,
                     "age_h": round((now - p.get("at", now)) / 3600, 1), "judge": p.get("judge"),
                     "archetype": p.get("archetype"), "prompt_version": p.get("prompt_version")})
        if score is None:
            continue
        for f in {x.split(":")[0] for x in (c.get("task") or {}).get("anchor_why", [])}:
            feats.setdefault(f, []).append(score)
        for t in b.data.get("brief", {}).get("topics", []):
            topics.setdefault(t, []).append(score)
        arch.setdefault(p.get("archetype") or "unknown", []).append(score)
    seen = [r["perf"] for r in rows if r["perf"] is not None]
    overall = sum(seen) / len(seen) if seen else 0
    snap = {"at": now, "with_metrics": len(seen), "avg_perf": round(overall, 1)}
    rep = {"job": job, "at": now, "posts": len(rows), "with_metrics": len(seen), "avg_perf": round(overall, 1),
           "tokens": tokens(b), "rows": rows, "snapshots": (b.data.get("snapshots") or []) + [snap]}
    if len(seen) >= 3:                                     # judge calibration: does a higher score mean more views?
        pairs = [(r["judge"], r["perf"]) for r in rows if r["perf"] is not None and r["judge"] is not None]
        if len(pairs) >= 3:
            mx, my = sum(x for x, _ in pairs) / len(pairs), sum(y for _, y in pairs) / len(pairs)
            cov = sum((x - mx) * (y - my) for x, y in pairs)
            sx = math.sqrt(sum((x - mx) ** 2 for x, _ in pairs)); sy = math.sqrt(sum((y - my) ** 2 for _, y in pairs))
            rep["judge_vs_perf_r"] = round(cov / (sx * sy), 2) if sx and sy else None
    lw = learned()
    tally = {}                                             # owner taste, recomputed from every label each time
    for c in _labels():
        for f in {x.split(":")[0] for x in c.get("why", [])}:
            tally[f] = tally.get(f, 0) + (1 if c["label"] == "owner_approved" else -1)
    lw["owner"] = {f: round(max(-1.0, min(1.0, 0.05 * n)), 2) for f, n in tally.items()}
    if seen:
        for key, groups in (("features", feats), ("topics", topics), ("archetypes", arch)):
            g = lw.setdefault(key, {})
            for k, val in _weights(groups, overall).items():
                g[k] = round(0.6 * g.get(k, 0) + 0.4 * val, 2)
        ex = {e["title"]: e for e in lw.get("examples", [])}
        for r in rows:
            if r["perf"] is not None and r["perf"] >= overall:
                c = b.clip(r["clip"]) or {}
                ex[r["title"]] = {"title": r["title"], "hook": c.get("hook"), "archetype": r["archetype"],
                                  "views": (r["metrics"] or {}).get("views", 0), "perf": r["perf"]}
        lw["examples"] = sorted(ex.values(), key=lambda e: -e["perf"])[:20]
        lw["runs"] = lw.get("runs", 0) + 1
    os.makedirs(os.path.dirname(LEARN), exist_ok=True)
    json.dump(lw, open(LEARN, "w"), indent=1)
    rep["learned"] = lw
    path = os.path.join(b.dir, "report.json"); json.dump(rep, open(path, "w"), indent=1)
    b.log("accountant", f"{len(seen)}/{len(rows)} posts have metrics").set(report=path, snapshots=rep["snapshots"]).save()
    return rep
