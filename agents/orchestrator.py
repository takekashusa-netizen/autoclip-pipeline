"""Lead agent: decides how many clips a long video deserves, delegates exact windows to Clipper workers,
sends their work through the Judge with a bounded fix loop, and hands the owner one review queue.

Rules (a model may refine the pick when ANTHROPIC_API_KEY is set; it answers in schemas.LEAD_PICKS by index
into this same candidate list, so it can never invent or compute a timestamp):
  1. signals     word timings (Whisper/SRT) + audio energy spikes + pauses + shot changes (agents/signals.py)
  2. candidates  every sentence is hook-scored (studio.tighten rules) + Scout boosts (+2 trending game or
                 learned topic) + learned hook-feature weights + energy (+1 when a spike >= 2.5x lands inside)
  3. windows     each strong sentence (>= 3) anchors a window snapped to sentence boundaries: one sentence of
                 lead-in when <= 6 s, whole sentences to TARGET s (max MAX_LEN); cut points moved onto shot changes
  4. count       auto = min(strong non-overlapping windows, 1 per 3 min of source, 12); --clips N overrides
  5. no speech   gameplay falls back to the loudest audio peaks
  6. fix loop    Judge failure codes map to deterministic fixes (snap to sentence, drop a slow first sentence,
                 trim/extend to the platform window); at most MAX_REVISIONS re-clips per clip, then it stands
  7. queue       only APPROVE clips scoring >= CREW_QUEUE reach the owner's review queue; the rest are kept
                 with their codes so the owner can still pull one in
  8. ledger      every model call's tokens land on the board: tokens per approved clip is the unit-cost metric"""
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor

from studio import tighten
from studio.common import StudioError, load_words, probe

from . import clipper, judge, llm, schemas, scout, signals
from .board import ROOT, Board, fingerprint

TARGET = float(os.environ.get("CREW_TARGET_S", "35"))
MIN_LEN, MAX_LEN = 15.0, 58.0
LEAD_MAX = 6.0
MAX_REVISIONS = int(os.environ.get("CREW_MAX_REVISIONS", "2"))
LABELS = os.path.join(ROOT, "data", "crew_labels.jsonl")


def archetype(why, has_words=True):
    w = " ".join(why)
    if not has_words:
        return "gameplay_peak"
    if "question" in w:
        return "curiosity_gap"
    if any(k in w for k in ("never", "nobody", "everybody", "everyone", "truth", "actually", "mistake", "worst")):
        return "contrarian_claim"
    if "loud+2" in w or "exclaim" in w or "energy" in w:
        return "high_emotion"
    if "number" in w:
        return "tactical_framework"
    return "story_payoff"


def _sent_at(sents, t):
    for i, s in enumerate(sents):
        if s["start"] - 0.2 <= t <= s["end"] + 0.4:
            return i
    return None


def _window(sents, i, j, dur, cuts):
    k = i
    a = sents[j]["start"]
    while k + 1 < len(sents) and sents[k + 1]["end"] - a <= MAX_LEN and sents[k]["end"] - a < TARGET:
        k += 1
    b, end_ok = sents[k]["end"], True
    if b - a < MIN_LEN:
        nxt = next((x for x in range(k + 1, len(sents)) if sents[x]["end"] - a >= MIN_LEN), None)
        if nxt is not None and sents[nxt]["end"] - a <= MAX_LEN:
            k, b = nxt, sents[nxt]["end"]
        else:
            b, end_ok = min(dur, a + MIN_LEN), False
    a2 = signals.snap_to_scene(max(0.0, a - 0.15), cuts)
    return {"src_in": round(a2, 3), "src_out": round(min(dur, b + 0.35), 3), "first": j, "last": k,
            "bounds": {"start_ok": True, "end_ok": end_ok}}


def _candidates(sents, scores, dur, cuts, spikes, ps):
    out = []
    for i, (s, sc) in enumerate(zip(sents, scores)):
        if sc["score"] < tighten.HOOK_MIN:
            continue
        j = i - 1 if i > 0 and s["start"] - sents[i - 1]["start"] <= LEAD_MAX else i
        w = _window(sents, i, j, dur, cuts)
        nw = sum(len(x["text"].split()) for x in sents[w["first"]:w["last"] + 1])
        w.update(anchor=i, score=sc["score"], why=sc["why"], hook=s["text"], archetype=archetype(sc["why"]),
                 density=nw / max(1.0, w["src_out"] - w["src_in"]),
                 energy_x=signals.spike_in(spikes, w["src_in"], w["src_out"]),
                 excerpt=signals.tagged_excerpt(sents, spikes, ps, w["src_in"], w["src_out"]))
        out.append(w)
    return out


def _energy_windows(dur, spikes, n):
    picked = []
    for s in sorted(spikes, key=lambda s: -s["x"]):
        if all(abs(s["t"] - p["t"]) > TARGET for p in picked):
            picked.append(s)
        if len(picked) >= n:
            break
    out = []
    for s in sorted(picked, key=lambda s: s["t"]):
        a = max(0.0, min(dur - TARGET, s["t"] - TARGET * 0.6))
        out.append({"src_in": round(a, 3), "src_out": round(min(dur, a + TARGET), 3), "score": 0, "why": ["energy"],
                    "hook": None, "archetype": "gameplay_peak", "energy_x": s["x"], "density": 0,
                    "bounds": {"start_ok": None, "end_ok": None}, "excerpt": f"[ENERGY SPIKE x{s['x']}]"})
    return out


def _pick(wins, n):
    wins = sorted(wins, key=lambda w: (-(w["score"] + min(2.0, w["density"] / 1.5)), w["src_in"]))
    out = []
    for w in wins:
        if all(w["src_out"] <= o["src_in"] or w["src_in"] >= o["src_out"] for o in out):
            out.append(w)
        if len(out) >= n:
            break
    return sorted(out, key=lambda w: w["src_in"])


def _lead(cands, n_max, brief_, usage):
    menu = [{"i": i, "start": c["src_in"], "end": c["src_out"], "rule_score": c["score"], "archetype": c["archetype"],
             "transcript": c["excerpt"]} for i, c in enumerate(cands[:30])]
    shots = learned_examples()
    ans, u = llm.ask("deep_video_reasoning",
                     "You are the lead editor of a short-form clipping crew. You choose which candidate windows ship. "
                     "First 3 seconds must stop the scroll; the clip must stand alone with zero context; prefer real "
                     "payoffs over hype. Times are exact and fixed: pick by index only.",
                     f"Trend/learned context: {json.dumps({k: brief_[k] for k in ('topics', 'games', 'boost_words')})}\n"
                     + (f"What actually performed for this audience before (few-shot): {json.dumps(shots)}\n" if shots else "")
                     + f"Candidates:\n{json.dumps(menu)}\n\nPick at most {n_max} (fewer if weak).",
                     schemas.LEAD_PICKS, 2000)
    _usage(usage, "lead", u)
    if not isinstance(ans, dict) or not isinstance(ans.get("picks"), list):
        return None, None
    seen, out = set(), []
    for p in ans["picks"]:
        i = p.get("i") if isinstance(p, dict) else None
        if isinstance(i, int) and 0 <= i < len(menu) and i not in seen and p.get("archetype") in schemas.ARCHETYPES:
            seen.add(i)
            out.append({**cands[i], "title": str(p.get("title", ""))[:90], "goal": str(p.get("goal", ""))[:160],
                        "archetype": p["archetype"], "caption_hook": " ".join(str(p.get("caption_hook", "")).split()[:6])})
    keep = []
    for w in out:
        if all(w["src_out"] <= o["src_in"] or w["src_in"] >= o["src_out"] for o in keep):
            keep.append(w)
    return (sorted(keep[:n_max], key=lambda w: w["src_in"]) or None), str(ans.get("reason", ""))[:300]


def learned_examples(n=5):
    ex = scout.learned().get("examples", [])
    return sorted(ex, key=lambda e: -e.get("views", 0))[:n]


def _usage(acc, who, u):
    if u:
        acc.append({"agent": who, **u})


def _fix(task, codes, sents, dur, platform):
    """deterministic repair for a REVISE verdict -> new window, or None when nothing can be fixed"""
    if not sents:
        return None
    a, b = task["src_in"], task["src_out"]
    lo, hi = judge.LIMITS.get(platform, judge.LIMITS["shorts"])
    i, k = _sent_at(sents, a + 0.2), _sent_at(sents, b - 0.4)
    if i is None or k is None:
        return None
    if "SLOW_START" in codes and k > i:
        i += 1
    if "TOO_LONG" in codes:
        while k > i and sents[k]["end"] - sents[i]["start"] > hi - 2:
            k -= 1
    if "TOO_SHORT" in codes:
        while k + 1 < len(sents) and sents[k]["end"] - sents[i]["start"] < lo + 3:
            k += 1
    na, nb = round(max(0.0, sents[i]["start"] - 0.15), 3), round(min(dur, sents[k]["end"] + 0.35), 3)
    end_ok = nb - na >= lo
    if (na, nb) == (round(a, 3), round(b, 3)) or nb <= na:
        return None
    return {**task, "src_in": na, "src_out": nb, "bounds": {"start_ok": True, "end_ok": end_ok}}


def plan(source, job, words=None, n=None, platform="shorts", workers=4, title="", framing="auto"):
    b = Board(job).set(status="planning", source=os.path.abspath(source), platform=platform, clips=[], usage=[])
    usage = b.data["usage"]
    info = probe(source); dur = info["duration"]
    b.log("orchestrator", f"source {dur / 60:.1f} min, {info['width']}x{info['height']}")
    if words is None:
        b.log("orchestrator", "transcribing (first run on a long video takes a while; cached after)")
        words = load_words(source)
        b.log("orchestrator", f"context: {len(words)} timestamped words" if words else
              "MISSING_CONTEXT: no transcript (.words.json, SRT or faster-whisper) - using audio peaks only")
    en = signals.energy(source) if info["has_audio"] else {"spikes": []}
    cuts = signals.scenes(source, duration=dur)
    ps = signals.pauses(words or [])
    b.log("signals", f"{len(en['spikes'])} energy spikes, {len(ps)} pauses, {len(cuts)} shot changes")
    brief_ = scout.brief(words or [], title)
    b.set(brief=brief_).log("scout", f"topics {brief_['topics']}, games {[g['game'] for g in brief_['games']]}, "
                            f"learned from {brief_['runs_learned_from']} runs")
    cap = min(12, max(1, math.ceil(dur / 180)))
    sents = tighten.sentences(words) if words else []
    if words:
        loud = signals.loudness(en, sents)
        boost = {w.lower() for w in brief_["boost_words"]} | {k for g in brief_["games"] for k in scout._keys(g["game"])}
        scores = []
        for s, ld in zip(sents, loud):
            sc, why = tighten.score_hook(s, ld)
            lw = sum(brief_["learned"].get(f.split(":")[0], 0) for f in why)
            if any(k in s["text"].lower() for k in boost):
                sc += 2; why = why + ["scout-boost"]
            if signals.spike_in(en["spikes"], s["start"] - 1, s["end"] + 3) >= 2.5:
                sc += 1; why = why + ["energy"]
            scores.append({"score": sc + max(-2, min(2, round(lw))), "why": why})
        cands = _candidates(sents, scores, dur, cuts, en["spikes"], ps)
        strong = _pick(cands, 99)
        count = n or min(len(strong), cap) or 1
        b.log("orchestrator", f"{len(sents)} sentences, {len(cands)} hook-anchored windows, {len(strong)} non-overlapping; "
              f"cutting {count} ({'owner set' if n else f'auto, cap 1 per 3 min = {cap}'})")
        chosen = _pick(cands, count)
        if llm.available() and cands:
            refined, reason = _lead(sorted(cands, key=lambda c: -c["score"]), count, brief_, usage)
            if refined:
                chosen = refined; b.log("orchestrator", f"lead model picked {len(chosen)}: {reason}")
        if not chosen:
            w = _window(sents, 0, 0, dur, cuts)
            chosen = [{**w, "score": 0, "why": ["no strong hook: opening"], "hook": None, "archetype": "story_payoff",
                       "energy_x": signals.spike_in(en["spikes"], w["src_in"], w["src_out"]), "density": 0, "excerpt": ""}]
    else:
        count = n or cap
        chosen = _energy_windows(dur, en["spikes"], count) or [
            {"src_in": 0.0, "src_out": min(dur, TARGET), "score": 0, "why": ["no signal"], "hook": None,
             "archetype": "gameplay_peak", "energy_x": 0, "bounds": {}, "excerpt": ""}]
        b.log("orchestrator", f"no speech: {len(chosen)} windows at the loudest moments")
    frame = framing
    if framing == "auto":
        frame = "speaker" if words and info["width"] > info["height"] and not brief_["games"] else "center"
    tasks = []
    for i, w in enumerate(chosen):
        t = {"id": f"clip{i + 1:02d}", "src_in": w["src_in"], "src_out": w["src_out"], "bounds": w.get("bounds", {}),
             "title": w.get("title") or (w.get("hook") or "")[:70], "anchor_why": w.get("why", []),
             "archetype": w.get("archetype", "story_payoff"), "energy_x": w.get("energy_x", 0),
             "rule_score": w.get("score", 0), "prompt_version": llm.PROMPT_VERSION,
             "instructions": {"aspect": "9:16", "framing": frame, "captions": "3-word burned, safe-zone",
                              "cold_open": bool(w.get("hook")), "caption_hook": w.get("caption_hook", ""),
                              "goal": w.get("goal") or (f"pay off: {w['hook']}" if w.get("hook") else "keep the loudest moment")}}
        tasks.append(schemas.task(t, dur))
    out_dir = os.path.join(b.dir, "clips")
    b.set(status="clipping", tasks=tasks).save()

    def work(t):
        history = []
        for rev in range(MAX_REVISIONS + 1):
            err = None
            for attempt in (1, 2):                    # transient worker failure: one retry with the window clamped
                try:
                    res = clipper.run(t, source, words or [], out_dir); break
                except Exception as e:                 # noqa: BLE001 - recorded with a code, never swallowed
                    err = str(e)[:300]; res = None
                    b.log("orchestrator", f"{t['id']} worker attempt {attempt}: {err}")
                    t = {**t, "src_in": max(0.0, t["src_in"]), "src_out": min(dur, t["src_out"])}
            if res is None:
                return t, None, {"decision": "REJECT", "failure_codes": ["WORKER_ERROR"], "error": err}, history
            res["bounds"] = t["bounds"]
            rv, u = judge.review(res); _usage(usage, "judge", u)
            v = judge.score(res, platform, brief_["learned"], rv)
            history.append({"rev": rev, "src_in": t["src_in"], "src_out": t["src_out"], "score": v["score"],
                            "decision": v["decision"], "codes": v["failure_codes"]})
            b.log("judge", f"{t['id']} rev {rev}: {v['score']}/100 {v['decision']} {v['failure_codes']}")
            if v["decision"] != "REVISE" or rev == MAX_REVISIONS:
                break
            nt = _fix(t, set(v["failure_codes"]), sents, dur, platform)
            if not nt:
                break
            b.log("orchestrator", f"{t['id']} fix {v['failure_codes']}: {t['src_in']}-{t['src_out']}s -> {nt['src_in']}-{nt['src_out']}s")
            t = schemas.task(nt, dur)
        if v["decision"] == "REVISE":                     # out of revisions: stands on its score
            v["decision"] = "APPROVE" if v["score"] >= judge.GATE else "REJECT"
            v["queue"] = v["decision"] == "APPROVE" and v["score"] >= judge.QUEUE
        return t, res, v, history

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(tasks)))) as pool:
        results = list(pool.map(work, tasks))
    clips = []
    for t, res, v, hist in results:
        if res is None:
            clips.append({"id": t["id"], "task": t, "status": "error", "judge": v, "error": v.get("error"), "history": hist})
            continue
        status = "queued" if v.get("queue") else "held" if v["decision"] == "APPROVE" else "rejected"
        clips.append({"id": t["id"], "task": t, "title": t["title"], "archetype": t["archetype"], **res,
                      "judge": v, "history": hist, "status": status})
    b.set(clips=clips, status="awaiting_approval", planned_at=time.time())
    b.data["approval_sheet"] = write_sheet(b)
    b.log("orchestrator", ", ".join(f"{sum(c['status'] == s for c in clips)} {s}" for s in ("queued", "held", "rejected", "error")))
    b.save()
    return b.data


def tokens(b):
    u = b.data.get("usage", [])
    tot = sum(x.get("in", 0) + x.get("out", 0) for x in u)
    n = sum(c["status"] in {"approved", "rendered", "posted"} for c in b.data["clips"]) or \
        sum(c["status"] == "queued" for c in b.data["clips"])
    return {"calls": len(u), "tokens": tot, "cache_read": sum(x.get("cache_read", 0) for x in u),
            "per_clip": round(tot / n) if n else None}


def write_sheet(b):
    L = [f"# Clip Crew review queue: {b.job}", "", f"Source: {b.data.get('source')}",
         f"Model usage: {tokens(b)}", "",
         f"Approve the queue: `python3 crew.py approve {b.job}`  |  pick: `--only clip01,clip03`  |  "
         "pull in a held/rejected one by naming it in --only", ""]
    order = {"queued": 0, "held": 1, "rejected": 2, "error": 3}
    for c in sorted(b.data["clips"], key=lambda c: order.get(c["status"], 9)):
        j = c.get("judge") or {}
        L.append(f"## {c['id']} [{c['status'].upper()}] {j.get('score', '-')}/100 {j.get('failure_codes')}")
        if c["status"] == "error":
            L += [f"Error: {c.get('error')}", ""]; continue
        L += [f"- {c['archetype']}: {c.get('title') or '(no title)'}",
              f"- Source {c['src_in']:.1f}-{c['src_out']:.1f}s -> {(c.get('stats') or {}).get('output_s', c['duration']):.1f}s, framing {c.get('framing')}",
              f"- Parts {j.get('parts')}", f"- Why: {'; '.join(j.get('why', []))}",
              f"- Revisions: {len(c.get('history', [])) - 1}", f"- Storyboard: {c.get('storyboard')}", ""]
    p = os.path.join(b.dir, "APPROVAL.md"); open(p, "w").write("\n".join(L)); return p


def _label(b, c, label):
    os.makedirs(os.path.dirname(LABELS), exist_ok=True)
    with open(LABELS, "a") as f:
        f.write(json.dumps({"t": time.time(), "job": b.job, "clip": c["id"], "label": label,
                            "archetype": c.get("archetype"), "why": (c.get("task") or {}).get("anchor_why", []),
                            "judge": (c.get("judge") or {}).get("score"), "codes": (c.get("judge") or {}).get("failure_codes"),
                            "prompt_version": (c.get("task") or {}).get("prompt_version"), "hook": c.get("hook")}) + "\n")


def approve(job, only=None, include_held=False):
    """owner decision; every queued clip the owner leaves out is stored as a labeled rejection"""
    b = Board(job)
    if b.data.get("status") not in {"awaiting_approval", "approved", "rendered"}:
        raise StudioError(f"{job}: nothing to approve (status {b.data.get('status')})")
    ids = set(only or [])
    n = 0
    for c in b.data["clips"]:
        if c["status"] not in {"queued", "held", "rejected"}:
            continue
        ok = c["id"] in ids if ids else (c["status"] == "queued" or (include_held and c["status"] == "held"))
        if not ok:
            if c["status"] == "queued" and ids:
                _label(b, c, "owner_rejected")
            continue
        if c["status"] == "rejected" and "COMPLIANCE_RISK" in (c.get("judge") or {}).get("failure_codes", []):
            b.log("owner", f"{c['id']} overrides a zero-tolerance compliance reject")
        if c.get("cutlist"):
            tighten.approve(c["cutlist"]); c["approved_sig"] = fingerprint(c["cutlist"])
        else:
            st = os.stat(c["clip"]); c["approved_sig"] = f"{st.st_size}:{int(st.st_mtime)}"
        c["status"] = "approved"; _label(b, c, "owner_approved"); n += 1
    b.set(status="approved", approved_at=time.time()).log("owner", f"approved {n} clip(s)").save()
    return {"approved": n, "clips": [c["id"] for c in b.data["clips"] if c["status"] == "approved"]}


def _still_approved(c):
    if c.get("cutlist"):
        return c.get("approved_sig") == fingerprint(c["cutlist"])
    st = os.stat(c["clip"]); return c.get("approved_sig") == f"{st.st_size}:{int(st.st_mtime)}"


def render(job, workers=2):
    b = Board(job)
    todo = [c for c in b.data["clips"] if c["status"] == "approved"]
    if not todo:
        raise StudioError(f"{job}: no approved clips - run approve first (nothing renders without owner approval)")
    for c in todo:
        if not _still_approved(c):
            raise StudioError(f"{c['id']}: plan changed after approval - review and approve again")
    final_dir = os.path.join(b.dir, "final")

    def one(c):
        try:
            return c, clipper.render(c, final_dir), None
        except Exception as e:                     # noqa: BLE001
            return c, None, str(e)[:300]
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo)))) as pool:
        for c, r, err in pool.map(one, todo):
            if err:
                c["status"] = "render_error"; c["error"] = err; b.log("clipper", f"{c['id']} render failed: {err}")
            else:
                c.update(final=r["final"], final_s=r["duration"], thumb=r["thumb"], status="rendered")
                b.log("clipper", f"{c['id']} rendered {r['duration']:.1f}s")
    b.set(status="rendered").save()
    return {"rendered": [c["final"] for c in b.data["clips"] if c["status"] == "rendered"],
            "errors": {c["id"]: c["error"] for c in b.data["clips"] if c["status"] == "render_error"}}
