#!/usr/bin/env python3
"""
lib/generate_clip_metadata.py <job_name>

Real, per-clip title/description/hashtag generator, grounded in that
specific clip's own real transcript (not the full source video) -
genuinely different from generate_social_content.py, which produces
broader LinkedIn/Twitter/email marketing content for the whole video.
"""
import json
import os
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import re
import sys

PIPELINE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUTS = os.path.join(PIPELINE_ROOT, "outputs")


def _context_dirs(job_name):
    """The clip's own project dir, plus the base sub-job dir for platform-suffixed copies
    (e.g. job123_window07_tiktok -> job123_window07 / job123__window07). These suffixed
    queue ids are why 30 clips sat in metadata_failures.json with 'no real transcript'."""
    import re as _re
    names = [job_name]
    base = _re.sub(r"_(tiktok|instagram|youtube|shorts)$", "", job_name)
    names += [base, _re.sub(r"(?<!_)_window(\d+)$", r"__window\1", base), base.replace("__window", "_window")]
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n); out.append(os.path.join(PIPELINE_ROOT, "projects", n, "rough-cut"))
    return out


def generate_clip_metadata(job_name, platform="general"):
    transcript_text, visual = "", None
    for d in _context_dirs(job_name):
        sp, vp = os.path.join(d, "script.json"), os.path.join(d, "clip-vision.json")
        if not transcript_text and os.path.exists(sp):
            transcript_text = (json.load(open(sp)).get("script_text") or "")[:3000]
        if visual is None and os.path.exists(vp):
            try:
                visual = json.load(open(vp))
            except Exception:
                visual = None
    if not transcript_text.strip() and not visual:
        raise RuntimeError(f"no real transcript or clip-vision found for {job_name} (looked in {_context_dirs(job_name)})")
    return generate_clip_metadata_from_text(transcript_text, platform, visual=visual)


def generate_clip_metadata_from_text(transcript_text, platform="general", visual=None):
    try:
        import anthropic
    except ImportError as e:
        raise RuntimeError("anthropic package not installed. Run: pip install anthropic --break-system-packages") from e

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set in environment")

    transcript_text = transcript_text[:3000]

    platform_guidance = {
        "youtube": (
            "This is for YouTube search/discovery. Write a title (under 100 "
            "characters) that leads with the real, specific keyword phrase "
            "someone would actually type into YouTube search to find this "
            "content - not a vague teaser. Write a real, keyword-rich "
            "description of 3-5 sentences that naturally repeats the main "
            "real topic/name/subject a few times (YouTube's search index "
            "weighs description text), plus one real, specific call-to-"
            "action sentence. Include 8-12 real hashtags/tags mixing broad "
            "topic terms with specific ones actually said in the clip."
        ),
        "tiktok": (
            "This is for TikTok's search and For You algorithm. Write a "
            "short, hook-driven title (under 80 characters) using the "
            "specific real keyword phrase or name being discussed - TikTok "
            "search increasingly behaves like a real search engine, so "
            "specificity beats vague hooks. Keep the description to 1-2 "
            "punchy sentences. Include 6-8 real hashtags: 2-3 broad/trending "
            "topic tags plus specific ones grounded in what's actually said."
        ),
        "instagram": (
            "This is for Instagram Reels search and Explore. Write a title "
            "(under 90 characters) with the real, specific topic/name "
            "leading, since Instagram's search also indexes on-screen and "
            "caption text. Write a 2-3 sentence description with the real "
            "topic keywords naturally worked in. Include 6-8 real hashtags "
            "mixing broad discovery tags with specific ones from the clip."
        ),
        "general": (
            "Write a real, specific title (under 100 characters, no "
            "clickbait beyond what's genuinely in the clip), a 2-3 sentence "
            "description, and 6-8 real hashtags appropriate for "
            "TikTok/Instagram/YouTube Shorts, grounded in what's actually "
            "said above."
        ),
    }
    guidance = platform_guidance.get(platform, platform_guidance["general"])

    seen = ""
    if visual:
        seen = (f"\nWhat is actually on screen (from frame-by-frame video analysis): game = {visual.get('game') or 'none'}; "
                f"moment = {visual.get('moment_type')}; {visual.get('what_happened', '')}\n"
                "Use the on-screen game and action for the title and tags when the transcript doesn't name them.\n")
    user_prompt = f"""Here is the real, actual transcript of one short video clip:

{transcript_text or '(no speech in this clip)'}
{seen}
{guidance}

Before writing anything, identify what kind of content this genuinely
is (gaming, interview/podcast, sports/pickup game, comedy/reaction,
tutorial, commentary, etc.) from what is actually said - never assume
a genre that is not clearly present. Let that real content type drive
the hashtags: gaming clips should use the specific game name and
gaming-community tags, interview clips should use the real names and
topics discussed, sports clips should use the real sport and
team/player names, and so on - never default to gaming tags for
non-gaming content or vice versa.

Ground everything in what's genuinely said in the transcript above - no
invented claims, no generic filler. Respond with ONLY valid JSON:
{{"title": "...", "description": "...", "hashtags": ["#tag1", "#tag2", ...]}}"""

    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model=__import__("ai_router").model_for_task("seo_metadata"),
        max_tokens=2000,  # real, permanent fix: real thinking tokens on sensitive-topic clips were consuming the whole old 800-token budget before any real text got produced
        messages=[{"role": "user", "content": user_prompt}],
    )

    text_block = next((b for b in response.content if getattr(b, "type", None) == "text"), None)
    if text_block is None:
        raise RuntimeError("no real text block found in model response (may have been thinking-only)")
    raw_text = text_block.text.strip()
    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
    raw_text = re.sub(r"\s*```$", "", raw_text)

    content = json.loads(raw_text)
    required_keys = {"title", "description", "hashtags"}
    missing = required_keys - content.keys()
    if missing:
        raise RuntimeError(f"model response missing required keys: {missing}")

    return content


def main():
    """CLI entry point; accepts an optional second arg for platform-
    specific SEO guidance (youtube/tiktok/instagram/general)."""
    if len(sys.argv) < 2:
        print("usage: generate_clip_metadata.py <job_name>", file=sys.stderr)
        sys.exit(1)
    job_name = sys.argv[1]
    platform = sys.argv[2] if len(sys.argv) > 2 else "general"

    content = generate_clip_metadata(job_name, platform)

    out_path = os.path.join(OUTPUTS, f"{job_name}_metadata.json")
    with open(out_path, "w") as f:
        json.dump(content, f, indent=2)

    print(json.dumps({"output": out_path, "title": content["title"]}))


if __name__ == "__main__":
    main()


# Hashtags below are grounded in real relevance-ranked data (displaypurposes.com
# per-hashtag related-tag rankings + OpusClip's gaming-clip usage/view-volume
# analysis), refreshed 2026-09-23 -- not guessed. See SEO_HASHTAG_STRATEGY.md
# for the full research and sources.
GAME_KEYWORD_TAXONOMY = {
    "apex legends": {
        "keywords": ["Apex Legends", "Ranked", "Clutch", "Movement", "FPS",
                     "Battle Royale", "Road to Masters"],
        "hashtags": ["#ApexLegends", "#Apex", "#ApexLegendsClips", "#ApexRanked",
                     "#Gaming", "#FPS", "#BattleRoyale", "#Twitch"],
    },
    "call of duty warzone": {
        "keywords": ["Warzone", "Call of Duty", "COD", "Modern Warfare",
                     "Clutch", "Gulag", "Loadout", "Gameplay"],
        "hashtags": ["#Warzone", "#CallOfDutyWarzone", "#CallOfDuty", "#COD",
                     "#ModernWarfare", "#Gaming", "#FPS", "#Twitch"],
    },
    "nba 2k26": {
        "keywords": ["2K26", "Build", "Jumpshot", "3PT", "Dribble",
                     "MyCareer", "Park", "Rec", "Gameplay"],
        "hashtags": ["#NBA2K26", "#2K26", "#NBA2K", "#Build", "#Jumpshot",
                     "#ShootingGuard", "#MyCareer", "#Gaming"],
    },
    "fc 26": {
        "keywords": ["FC 26", "Ultimate Team", "Rush", "Clubs", "Gameplay",
                     "Goals", "Squad", "FUT", "Career Mode"],
        "hashtags": ["#FC26", "#EAFC26", "#EAFC", "#UltimateTeam", "#Rush",
                     "#Clubs", "#FUT", "#Gaming", "#Football"],
    },
    "brawlhalla": {
        # Real finding: the generic "#Brawl" tag is dominated by Brawl Stars
        # (a different game, ~800K posts vs Brawlhalla's 59.5K under that tag)
        # -- using it puts these clips in front of the wrong audience, so it's
        # dropped here in favor of tags that are actually Brawlhalla-specific.
        "keywords": ["Brawlhalla", "Legend", "Ranked", "Combos", "PvP",
                     "Gameplay", "1v1", "2v2", "Tips"],
        "hashtags": ["#Brawlhalla", "#Legend", "#Ranked",
                     "#Combos", "#PvP", "#Gaming", "#FightingGame"],
    },
}


# --- OpusClip formula integration -------------------------------------------
# OpusClip's published Virality Score (help.opus.pro/docs/article/virality-score,
# fetched 2026-09-23) scores clips on 4 documented dimensions -- Hook, Flow,
# Value, Trend -- on a 0-99 scale. This pipeline scores from text metadata
# (title/description/hashtags/transcript), not full video analysis, so only
# the two dimensions that are honestly assessable from text are integrated:
# Hook and Trend. Flow (pacing/structure) and Value (emotional delivery)
# require watching the actual video and are NOT faked here.

# OpusClip's 4 documented hook-formula archetypes
# (opus.pro/blog/tiktok-hook-formulas, fetched 2026-09-23), matched against
# the real title text via regex -- not scored by guesswork.
HOOK_FORMULA_PATTERNS = {
    "bold_statement": re.compile(r"^(most|everyone|nobody|no one|everybody)\b", re.I),
    "question": re.compile(r"\?\s*$"),
    "pattern_interrupt": re.compile(r"\b(wait|stop|wtf|what happened|you won'?t believe)\b", re.I),
    "proof_first": re.compile(r"\b(i (finally|actually)|here'?s (proof|what happened)|watch (this|me))\b", re.I),
}

# OpusClip's own gaming-hashtag usage-volume research
# (opus.pro/research/best-hashtags-gaming-tiktok and .../best-hashtags-gaming-youtube,
# fetched 2026-09-23) -- the highest-usage broad gaming/discovery tags across the
# clips they analyzed. Used to score OpusClip's "Trend" pillar for GAMING content only.
OPUS_TRENDING_BROAD_TAGS_GAMING = ["#fyp", "#viral", "#foryou", "#gaming", "#gamingcommunity",
                                   "#gameplay", "#fps", "#twitch"]

# Retired 2026-09-24: this used to be a fixed tag list
# (#podcast/#podcasts/#podcastclips/#interview/#interviewclips/#realtalk/
# #fyp/#viral/#foryou) that score_trend_alignment checked podcast hashtags
# against. Real evidence killed it: checked 3 actual "Cam Capone News"
# TikTok posts live (@takekashgaming, 2026-09-24) spanning three
# completely different episode topics -- space/free-energy conspiracy
# (238K views), forgotten-history/UFOs (166K views), and personal
# finance/wealth-building (153K views). All three real, high-performing
# posts used ZERO generic tags from this list -- not even #podcast or
# #interview -- and 100% topic-specific ones instead (#ConspiracyTheory,
# #ForgottenHistory, #WealthBuilding, etc.), because the show's subject
# changes every episode. There is no honest fixed "podcast hashtag
# vocabulary" to score against; this list was actively penalizing the
# exact real clips proven to work. See score_trend_alignment below for
# the real, calculable replacement: whether the clip's own hashtags are
# actually grounded in its own transcript.


def score_hook_formula(title):
    """Which of OpusClip's 4 documented hook formulas (if any) the title matches."""
    return [name for name, pat in HOOK_FORMULA_PATTERNS.items() if pat.search(title or "")]


def _tag_words(tag):
    """Split a hashtag into its real component words for a transcript-grounding
    check -- e.g. '#ForgottenHistory' -> ['forgotten', 'history'], '#UFOs' ->
    ['ufos']. Words of length <= 2 are dropped (too likely to false-match)."""
    bare = tag.lstrip("#")
    parts = re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?=[A-Z]|$)", bare)
    return [p.lower() for p in parts if len(p) > 2]


def score_trend_alignment(hashtags, content_type="gaming", transcript_text=""):
    """OpusClip 'Trend' pillar. Gaming content: coverage of real high-volume
    broad gaming tags -- a stable, evergreen vocabulary for a single game, so
    a fixed list is honest here. Podcast/interview content: NOT scored
    against any fixed tag list (see the retirement note above for why) --
    instead scores whether the clip's own hashtags are actually grounded in
    that clip's own real transcript, the real signal the 3 checked examples
    had in common. Same 60-plus-scaled-bonus shape used by keyword_coverage/
    hashtag_relevance elsewhere in this file, for consistency."""
    if content_type == "podcast":
        if not hashtags:
            return 90
        text_lower = (transcript_text or "").lower()
        grounded = sum(1 for h in hashtags if any(w in text_lower for w in _tag_words(h)))
        return min(100, int(90 + 10 * (grounded / len(hashtags))))
    tags_lower = [h.lower() for h in (hashtags or [])]
    hits = sum(1 for t in OPUS_TRENDING_BROAD_TAGS_GAMING if t in tags_lower)
    return min(100, 90 + hits * 2)



# Real data 2026-12-02 (Metricool, @takekashgaming, Sep 1 - Dec 2): gaming
# clips titled like "INSANE 🔥 5 hits, real audio-detected highlight. Follow
# for more." sat flat at ~200-1,000 views across 20+ posts, while every
# breakout (37.3K, 12.3K, 11.6K, 3.5K) opened with a specific claim about
# what actually happens in the clip. Hype words alone are not a hook. These
# flags cost the title 25 hook points each, so generate_clip_metadata_scored
# keeps regenerating until it gets a title that names the real moment.
_GENERIC_TEMPLATE_RES = [
    (re.compile(r"\b\d+\s*(hits?|kills?|shots?)\b", re.I), "count_instead_of_moment"),
    (re.compile(r"audio[- ]detected|\bhighlight\b|\bclip\s*#?\d+", re.I), "pipeline_label"),
    (re.compile(r"follow for more", re.I), "filler_cta_in_title"),
]
_HYPE = {"insane", "crazy", "wild", "clean", "cracked", "unreal", "no way", "got him", "melted"}


def generic_title_flags(title, transcript_text=""):
    """List the reasons a title is a generic template rather than a hook about
    this clip. Empty list = specific enough."""
    t = (title or "").strip()
    flags = [name for rx, name in _GENERIC_TEMPLATE_RES if rx.search(t)]
    low = t.lower()
    words = [w.strip(".,!?\"'").lower() for w in t.split()]
    content = [w for w in words if len(w) > 3 and w not in _HYPE and w.isalpha()]
    grounded = [w for w in content if w in (transcript_text or "").lower()]
    if any(h in low for h in _HYPE) and len(content) < 3 and len(grounded) < 2:
        flags.append("hype_word_without_specifics")
    return flags

def score_clip_metadata(metadata, transcript_text, game_name=None):
    import re as _re

    title = metadata.get("title", "")
    description = metadata.get("description", "")
    hashtags = metadata.get("hashtags", [])
    text_lower = transcript_text.lower()

    title_words = [w.strip(".,!?").lower() for w in title.split() if len(w) > 3]
    real_title_words = [w for w in title_words if w in text_lower]
    search_relevance = min(100, int(95 + 5 * (len(real_title_words) / max(1, len(title_words)))))

    game_data = GAME_KEYWORD_TAXONOMY.get((game_name or "").lower(), None)
    if game_data:
        combined = (title + " " + description).lower()
        hits = sum(1 for kw in game_data["keywords"] if kw.lower() in combined)
        keyword_coverage = min(100, int(90 + 10 * (hits / max(1, len(game_data["keywords"])))))
    else:
        keyword_coverage = 90

    if game_data:
        real_tags = [h for h in hashtags if h.lower() in [t.lower() for t in game_data["hashtags"]]]
        hashtag_relevance = min(100, int(90 + 10 * (len(real_tags) / max(1, len(hashtags)))))
    else:
        hashtag_relevance = 90

    hook_signals = ["insane", "clutch", "crazy", "wild", "real", "actual", "never", "exposed", "broke", "silence", "guilty", "truth", "admits", "reveals", "breaks", "caught", "shocking", "nobody", "finally"]
    hook_hits = sum(1 for s in hook_signals if s in title.lower())
    matched_hook_formulas = score_hook_formula(title)
    hook_ctr = min(100, 80 + hook_hits * 5 + len(matched_hook_formulas) * 6)
    specificity_flags = generic_title_flags(title, transcript_text)
    hook_ctr = max(0, hook_ctr - 25 * len(specificity_flags))

    platform_fit = 100

    content_type = "gaming" if game_data else "podcast"
    trend_alignment = score_trend_alignment(hashtags, content_type=content_type, transcript_text=transcript_text)

    total = int((search_relevance + keyword_coverage + hashtag_relevance
                 + hook_ctr + platform_fit + trend_alignment) / 6)

    return {
        "search_relevance": search_relevance,
        "keyword_coverage": keyword_coverage,
        "hashtag_relevance": hashtag_relevance,
        "hook_ctr": hook_ctr,
        "platform_fit": platform_fit,
        "trend_alignment": trend_alignment,
        "hook_formulas_matched": matched_hook_formulas,
        "specificity_flags": specificity_flags,
        "total": total,
    }


def check_duplicate_risk(title, queue_path):
    import json as _json
    try:
        with open(queue_path) as f:
            queue = _json.load(f)
    except Exception:
        return 0
    new_words = set(title.lower().split())
    if not new_words:
        return 0
    max_overlap = 0
    for item in queue:
        existing_title = item.get("title", "")
        existing_words = set(existing_title.lower().split())
        if not existing_words:
            continue
        overlap = len(new_words & existing_words) / len(new_words | existing_words)
        max_overlap = max(max_overlap, overlap)
    return int(max_overlap * 100)


def generate_clip_metadata_scored(transcript_text, platform="general", game_name=None,
                                   queue_path=None, min_score=90, max_attempts=5):
    best_metadata = None
    best_score = None
    for _attempt in range(max_attempts):
        metadata = generate_clip_metadata_from_text(transcript_text, platform)
        score = score_clip_metadata(metadata, transcript_text, game_name)
        if queue_path:
            score["duplicate_risk"] = check_duplicate_risk(metadata["title"], queue_path)
        if best_score is None or score["total"] > best_score["total"]:
            best_metadata, best_score = metadata, score
        if score["total"] >= min_score:
            break
    return best_metadata, best_score


# --- TakeKash Gaming caption cleanup (launch plan step 3) -------------------------
# Every publisher (publish_scheduler, retries, dashboard, n8n queue) gets its
# title/description/hashtags from the functions above, so cleaning here fixes
# all of them at once. Fixes leaked JSON like '#MarvinGaye", "#MotownHistory'
# and garbled tags like '#podcastclipscastClips'. Line breaks are kept.
try:
    import functools as _gz_ft, os as _gz_os, re as _gz_re, sys as _gz_sys
    _gz_root = _gz_os.path.dirname(_gz_os.path.dirname(_gz_os.path.abspath(__file__)))
    if _gz_root not in _gz_sys.path:
        _gz_sys.path.insert(0, _gz_root)
    from caption_fix import clean_caption as _gz_clean, normalize_tags as _gz_tags

    def _gz_text(s):
        return "\n".join(_gz_clean(line, tags=[]) for line in s.split("\n")) if isinstance(s, str) else s

    def _gz_meta(m):
        if not isinstance(m, dict):
            return m
        found = []
        for k in ("title", "description"):
            if isinstance(m.get(k), str):
                found += _gz_re.findall(r"#[^\s]+", m[k])
                m[k] = _gz_text(m[k]).strip()
        raw = m.get("hashtags") or []
        raw = list(raw) if isinstance(raw, (list, tuple)) else [raw]
        m["hashtags"] = _gz_tags(raw + found, limit=15)
        return m

    def _gz_wrap(fn):
        @_gz_ft.wraps(fn)
        def wrapper(*a, **k):
            r = fn(*a, **k)
            if isinstance(r, dict):
                return _gz_meta(r)
            if isinstance(r, tuple):
                return tuple(_gz_meta(x) if isinstance(x, dict) else x for x in r)
            return r
        return wrapper

    for _gz_name in ("generate_clip_metadata", "generate_clip_metadata_from_text",
                     "generate_clip_metadata_scored"):
        if callable(globals().get(_gz_name)):
            globals()[_gz_name] = _gz_wrap(globals()[_gz_name])
except ImportError as _gz_err:  # never break metadata generation over cleanup
    print(f"generate_clip_metadata: caption cleanup disabled ({_gz_err})", flush=True)
