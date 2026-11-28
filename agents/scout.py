"""Scout: decides what this run should clip FOR before anything is cut.

Inputs it combines (all real data, no guesses):
  - the video's own transcript, matched against the SEO topic bank (lib/seo_popular.BANK)
  - games the transcript names, ranked by the live trend cache (lib/gaming_trends.py; seed list offline)
  - learned weights from the Accountant (data/crew_learning.json): hook features and topics that got views
Output: a brief {topics, games, boost_words, learned} the Orchestrator uses to rank windows."""
import json
import os
import re
import sys

from .board import ROOT

sys.path.insert(0, os.path.join(ROOT, "lib"))
LEARN = os.path.join(ROOT, "data", "crew_learning.json")


def learned():
    try:
        return json.load(open(LEARN))
    except Exception:
        return {"features": {}, "topics": {}, "runs": 0}


_GENERIC = {"call", "dead", "tom", "league", "grand", "escape", "counter", "marvel", "ea", "nba", "the"}


def _keys(game):
    """distinctive ways a streamer says a game: full name, the part after ':', a distinctive first word"""
    g = re.sub(r"[^a-z0-9: ]", "", game.lower())
    keys = {g.replace(":", "")}
    if ":" in g:
        keys.add(g.split(":", 1)[1].strip())
    first = g.split()[0] if g.split() else ""
    if len(first) >= 4 and first not in _GENERIC:
        keys.add(first)
    if re.search(r"\b2k\d\d\b", g):
        keys.add(re.search(r"2k\d\d", g).group(0))
    return {k for k in keys if k}


def merged(lw):
    """performance weights + the owner's approve/reject taste, one map in -2..+2"""
    f, o = lw.get("features", {}), lw.get("owner", {})
    return {k: round(max(-2.0, min(2.0, f.get(k, 0) + o.get(k, 0))), 2) for k in set(f) | set(o)}


def brief(words, title=""):
    import seo_popular
    text = (title + " " + " ".join(w["word"] for w in words)).lower()
    topics = []
    for name, (rx, _h, _t) in seo_popular.BANK.items():
        hits = len(re.findall(rx, text, re.I))
        if hits and name != "shorts":           # 'shorts' matches everything; it is the fallback, not a signal
            topics.append((name, hits))
    topics.sort(key=lambda x: -x[1])
    games = []
    try:
        import gaming_trends
        trends = gaming_trends.load()
        for g in (trends.get("games") if isinstance(trends, dict) else trends) or []:
            name = g if isinstance(g, str) else g.get("name", "")
            if name and any(re.search(r"\b" + re.escape(k) + r"\b", text) for k in _keys(name)):
                games.append({"game": name, "rank": gaming_trends.trend_rank(name, trends)})
    except Exception:
        pass
    lw = learned()
    boost = sorted(lw.get("topics", {}), key=lambda k: -lw["topics"][k])[:5]
    return {"topics": [t for t, _ in topics[:4]] or ["shorts"], "games": games[:3],
            "boost_words": boost, "learned": merged(lw), "runs_learned_from": lw.get("runs", 0)}
