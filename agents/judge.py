"""Judge: strict QA on every planned clip, before the owner sees it. Output follows schemas.verdict.

Score (0-100):
  HOOK (25)        tighten's word-aligned hook score x3.5; learned bonus from the Accountant (max +/-4)
  FIRST 3 S (15)   speech starts within 1.0 s (+5), >= 5 words or the cold-open hook inside 3 s (+5),
                   a question / number / strong word inside 3 s (+5). A first sentence running > 5 s with
                   no hook is a SLOW_START
  PACING (25)      2.0-3.6 words/s (120-216 wpm) full marks; dead air removed; one cut every 2-8 s
  COMPLIANCE (20)  platform length window, 1080x1920, mild profanity -4 each (bleeped at render), captions
                   inside the platform safe zone (renderer places them; verified here)
  CONTEXT (15)     starts and ends on sentence boundaries (the Orchestrator records whether it could)
Decision:
  REJECT   zero tolerance: slurs, or the review model flags defamation / unsafe / misleading-out-of-context
  REVISE   a fixable code (MID_SENTENCE_CUT, SLOW_START, TOO_LONG, TOO_SHORT); the Orchestrator applies a
           deterministic fix and re-clips, at most MAX_REVISIONS times
  APPROVE  score >= GATE; only APPROVE clips scoring >= QUEUE go to the owner's review queue"""
import json
import os
import re
import sys

from . import schemas
from .board import ROOT

sys.path.insert(0, os.path.join(ROOT, "lib"))
GATE = int(os.environ.get("CREW_GATE", "60"))
QUEUE = int(os.environ.get("CREW_QUEUE", "70"))
LIMITS = {"shorts": (15, 60), "tiktok": (15, 90), "instagram": (15, 90)}
SLURS = re.compile(r"\b(nigger|nigga|faggot|fag|retard|retarded)\b", re.I)
FIXABLE = {"MID_SENTENCE_CUT", "SLOW_START", "TOO_LONG", "TOO_SHORT"}
CAPTION_BOTTOM_PX = 400          # renderer: caption baseline 400 px above the bottom edge (TikTok UI is 320)
CAPTION_SIDE_PX = 100
STRONG3 = re.compile(r"\?|\d|\b(why|how|what|never|insane|crazy|secret|nobody|watch|wait|no way|clutch|biggest|truth)\b", re.I)


def _band(x, lo, hi, soft):
    if lo <= x <= hi:
        return 1.0
    return max(0.0, 1 - (lo - x if x < lo else x - hi) / soft)


def _out_words(res):
    wp = os.path.splitext(res["clip"])[0] + ".words.json"
    words = json.load(open(wp)) if os.path.exists(wp) else []
    if not res.get("cutlist"):
        return words
    from .clipper import _remap
    return _remap(words, json.load(open(res["cutlist"]))["shots"])


def score(res, platform="shorts", learned=None, review=None):
    import safe_zones
    from content_filter import _PATTERN
    why, parts, codes = [], {}, []
    stats = res.get("stats") or {}
    out_s = float(stats.get("output_s") or res.get("duration", 0))
    cl = json.load(open(res["cutlist"])) if res.get("cutlist") else {}
    hook = cl.get("hook")
    words = _out_words(res)
    text = " ".join(w["word"] for w in words)
    # HOOK
    h = 0.0
    if hook:
        bonus = sum((learned or {}).get(f.split(":")[0], 0) for f in hook.get("why", []))
        h = min(25.0, 3.5 * hook["score"] + max(-4.0, min(4.0, bonus)))
        why.append(f"hook '{hook['text'][:60]}' ({', '.join(hook['why'])})")
    elif words:
        why.append("no sentence strong enough to cold-open")
    parts["hook"] = round(max(0.0, h), 1)
    # FIRST 3 SECONDS
    f3 = 0.0
    first3 = [w for w in words if w["start"] < 3.0]
    if words and words[0]["start"] <= 1.0: f3 += 5
    if len(first3) >= 5 or hook: f3 += 5
    if STRONG3.search(" ".join(w["word"] for w in first3)): f3 += 5
    parts["first3"] = f3
    if words:
        sents = re.split(r"(?<=[.!?])\s+", text)
        n0 = len(sents[0].split()) if sents else 0
        first_end = words[min(n0, len(words)) - 1]["end"] if n0 else 0
        if not hook and first_end > 5.0 and f3 < 10:
            codes.append("SLOW_START"); why.append(f"slow windup: first sentence runs {first_end:.1f}s with no hook")
    if not words and res.get("energy_x", 0) < 1.8:
        codes.append("WEAK_HOOK")
    # PACING
    wps = len(words) / out_s if out_s else 0
    tighter = stats.get("tighter_pct", 0); cuts = stats.get("cuts", 0); gap = out_s / (cuts + 1) if out_s else 0
    if words:
        p = 15 * _band(wps, 2.0, 3.6, 1.5) + 5 * min(1.0, tighter / 15.0) + 5 * _band(gap, 2.0, 8.0, 6.0)
        why.append(f"{wps * 60:.0f} wpm, {tighter}% dead air cut, a cut every {gap:.1f}s")
        if wps < 1.2:
            codes.append("BAD_PACING")
    else:
        p = 12.5 + min(12.5, 4 * res.get("energy_x", 0))        # gameplay: the audio peak carries it
        why.append(f"no speech; loudest moment x{res.get('energy_x', 0)} the source median")
    parts["pacing"] = round(p, 1)
    # COMPLIANCE
    lo, hi = LIMITS.get(platform, LIMITS["shorts"])
    c = 20.0
    if out_s > hi:
        c -= 8; codes.append("TOO_LONG"); why.append(f"{out_s:.1f}s over the {platform} {hi}s limit")
    elif out_s < lo:
        c -= 8; codes.append("TOO_SHORT"); why.append(f"{out_s:.1f}s under {lo}s")
    mild = [m for m in _PATTERN.findall(text) if not SLURS.fullmatch(m)]
    if mild:
        c -= min(8, 4 * len(mild)); why.append(f"{len(mild)} profanity (bleeped at render)")
    sz = safe_zones.safe_zone_profile("tiktok")
    if CAPTION_BOTTOM_PX < 1920 - sz["safe_bottom"] or CAPTION_SIDE_PX < 1080 - sz["safe_right"]:
        c -= 6; why.append("captions overlap platform UI")
    parts["compliance"] = round(max(0.0, c), 1)
    hard = SLURS.findall(text)
    flags = [f for f in (review or {}).get("flags", []) if f in {"misleading_out_of_context", "defamation_risk", "unsafe"}]
    if hard or flags:
        codes.append("COMPLIANCE_RISK"); why.append("zero-tolerance: " + ", ".join(
            ([f"{len(hard)} slur(s)"] if hard else []) + flags))
    if (review or {}).get("flags") and "needs_context" in review["flags"]:
        codes.append("MISSING_CONTEXT")
    # CONTEXT
    x = 15.0
    b = res.get("bounds") or {}
    if b.get("start_ok") is False or b.get("end_ok") is False:
        x -= 7 if b.get("start_ok") is False else 0
        x -= 8 if b.get("end_ok") is False else 0
        codes.append("MID_SENTENCE_CUT"); why.append("window cuts a sentence")
    parts["context"] = x
    total = int(round(sum(parts.values())))
    if total < GATE and words and not hook and "WEAK_HOOK" not in codes:
        codes.append("WEAK_HOOK")
    if "COMPLIANCE_RISK" in codes:
        decision = "REJECT"
    elif FIXABLE & set(codes):
        decision = "REVISE"
    elif total >= GATE:
        decision = "APPROVE"
    else:
        decision = "REJECT"
    v = {"score": total, "parts": parts, "decision": decision, "failure_codes": sorted(set(codes)) or ["NONE"],
         "queue": decision == "APPROVE" and total >= QUEUE, "gate": GATE, "why": why}
    if review:
        v["second_opinion"] = review
    return schemas.verdict(v)


def review(res):
    """optional second opinion from the review model; it can only add flags, never raise a score"""
    from . import llm
    if not llm.available() or not res.get("clip"):
        return None, {}
    wp = os.path.splitext(res["clip"])[0] + ".words.json"
    text = " ".join(w["word"] for w in json.load(open(wp)))[:3000] if os.path.exists(wp) else ""
    ans, usage = llm.ask("final_quality_review", "You are the executive producer and brand-safety officer for a "
                         "short-form clipping crew. Flag problems; do not praise.",
                         "Transcript of one vertical clip:\n" + text, schemas.REVIEW, 400)
    if isinstance(ans, dict) and isinstance(ans.get("flags"), list):
        return {"flags": [f for f in ans["flags"] if isinstance(f, str)][:5], "note": str(ans.get("note", ""))[:200]}, usage
    return None, usage
