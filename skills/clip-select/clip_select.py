#!/usr/bin/env python3
"""
skills/clip-select/select.py

Given a full transcript (rough-cut's script.json, already filler-removed)
and a target clip length, picks the K best non-overlapping windows to turn
into standalone clips — this is the actual "paste in a 4hr stream, get
clips out" feature.

Scoring priority: highlight (kills/clutch/hype) > hook (first line) >
stat/list_item > everything else. Ties broken by earlier-in-source first.
Reuses beat_planner's classify() so a beat tagged "highlight" here is the
same thing graphics-plan renders a card for later.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "graphics-plan"))
from beat_planner import classify  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "lib"))
from visual_analysis import motion_beats  # noqa: E402
from audio_analysis import transient_beats  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
try:  # optional: chat-proven + game-event signals (studio/signals.py). No file = no change in behaviour.
    from studio.signals import Signals, window_for  # noqa: E402
except Exception:  # pragma: no cover - studio package missing on an old checkout
    Signals = None

PRIORITY = {"clip_call": 5, "impact": 4, "action": 3, "highlight": 3, "trash_talk": 3, "funny": 3, "rage": 3, "hype": 3,
            "hook": 2, "stat": 1, "list_item": 1, "question": 1, "hot_take": 1}

# 2026-09-17: user wants the WHOLE fight, not a fixed short slice — a real
# engagement is now allowed to run this long if that's genuinely how long
# it took (multiple squads, revives, repositioning). clip_length (from the
# CLI, normally 30s) is still used as the FLOOR for a short/isolated beat
# (padded up so it isn't a jarring few-second clip) but no longer caps a
# real, sustained fight — only this ceiling does.
MAX_ENGAGEMENT_SEC = float(os.environ.get("CLIP_SELECT_MAX_SEC") or 180)  # ~3 minutes; customer clips cap at 60 s

# Below this, a clip isn't worth publishing on its own — a single stray
# loud blip with nothing to back it up. Raised 2026-09-17 per the user:
# fewer, genuinely strong clips beats padding every video out to a fixed
# clip count with marginal ones. A video with no engagement above this
# bar simply yields fewer clips (or none) rather than forcing weak picks.
QUALITY_FLOOR = 40


def fill_windows(picked, count, below_floor, kept, duration, length, visual_analysis, audio_analysis):
    """Customer jobs (CLIP_SELECT_FILL=1): someone is waiting for `count` clips, so the quality bar orders the video instead
    of emptying it. First the best moments under the bar, then the windows with the most talk, sound and motion.
    Menus and loading screens are still skipped while there is anything else."""
    length = min(length, duration)
    free = lambda a, b: not any(a < p["end"] and b > p["start"] for p in picked)
    for c in sorted(below_floor, key=lambda c: -c["engagement_score"]):
        if len(picked) < count and free(c["start"], c["end"]):
            picked.append(c)
    trans = (audio_analysis or {}).get("transients", [])
    grid = []
    t = 0.0
    while t + length <= duration + 0.01:
        a, b = round(t, 2), round(min(duration, t + length), 2)
        said = [s for s in kept if s["end"] > a and s["start"] < b]
        talk = sum(min(b, s["end"]) - max(a, s["start"]) for s in said) / max(length, 1)
        loud = sum(x["energy"] for x in trans if a <= x["time"] < b)
        grid.append({"start": a, "end": b, "talk": talk, "loud": loud, "move": motion_elevation(a, b, visual_analysis),
                     "text": " ".join(s["text"] for s in said), "menu": is_mostly_loading_screen(a, b, visual_analysis)})
        t += max(1.0, length / 3)
    top = max((g["loud"] for g in grid), default=0) or 1
    for g in sorted(grid, key=lambda g: (g["menu"], -(g["talk"] + g["loud"] / top + min(2, g["move"]) / 2))):
        if len(picked) >= count:
            break
        if free(g["start"], g["end"]):
            picked.append({"start": g["start"], "end": g["end"], "score": 0, "engagement_score": 0, "text": g["text"]})
    return sorted(picked, key=lambda c: c["start"])


def score(tags):
    return max((PRIORITY.get(t, 0) for t in tags), default=0)


def is_mostly_loading_screen(start, end, visual_analysis, threshold=0.6, motion_threshold=0.015):
    """Excludes a candidate whose time window is predominantly loading-
    screen/menu/lobby content. Two independent signals, either one is
    enough to exclude:
      1. Per-frame flat/low-detail classification (classify_frame) —
         catches genuine loading screens (flat background, spinner).
      2. Sustained low motion across the WHOLE window — catches lobby/
         menu screens that DON'T look flat (character models, UI,
         real detail) but have far less actual motion than real
         gameplay, since nothing is actually happening on screen yet.
         A single calm moment in real gameplay won't trigger this
         (needs the AVERAGE across the full window to stay low, not
         just one still frame), so a brief pause doesn't false-positive.
    """
    if not visual_analysis:
        return False
    samples = [s for s in visual_analysis.get("samples", []) if start <= s["time"] < end]
    if not samples:
        return False

    loading_count = sum(1 for s in samples if s.get("is_loading_screen"))
    if (loading_count / len(samples)) >= threshold:
        return True

    motion_scores = [s.get("motion_score", 0) for s in samples]
    avg_motion = sum(motion_scores) / len(motion_scores)
    return avg_motion < motion_threshold


def motion_elevation(start, end, visual_analysis):
    """How much higher the average on-screen motion is during [start,end)
    versus this video's OWN overall average — a real, independently-
    computed cross-check for an audio-detected engagement (a genuine
    firefight usually also shows elevated motion: strafing, aiming,
    getting hit; a loud one-off sound over an otherwise static screen is
    weaker evidence). Returns 1.0 (no elevation, or no data) when it can't
    be computed, never negative."""
    if not visual_analysis:
        return 1.0
    all_samples = visual_analysis.get("samples", [])
    if not all_samples:
        return 1.0
    window_samples = [s for s in all_samples if start <= s["time"] < end]
    if not window_samples:
        return 1.0
    overall_avg = sum(s.get("motion_score", 0) for s in all_samples) / len(all_samples)
    if overall_avg <= 0:
        return 1.0
    window_avg = sum(s.get("motion_score", 0) for s in window_samples) / len(window_samples)
    return window_avg / overall_avg


def trim_dead_tail(start, end, visual_analysis, max_trim_sec=10.0,
                    static_motion_floor=0.015, min_duration=8.0):
    """Real fix 2026-09-17: a clip's rendered end can land past the real
    action into a squad-eliminated / respawn-menu screen that
    classify_frame doesn't reliably flag as a 'loading screen' (it isn't
    flat/spinner-like — it has UI text, a scoreboard, a map) but IS
    visually static: almost nothing moves frame to frame while a player
    sits there. Rather than keeping the dead seconds or throwing out the
    whole clip over them, trim them off the end and keep the real content
    that came before. Walks backward from the end while samples stay
    dead (loading-screen-flagged or near-zero motion), stopping at the
    first real sample, a max trim budget, or the minimum clip length —
    whichever comes first."""
    if not visual_analysis:
        return start, end
    samples = sorted(
        (s for s in visual_analysis.get("samples", []) if start <= s["time"] < end),
        key=lambda s: s["time"],
    )
    if len(samples) < 3:
        return start, end

    trimmed_end = end
    for s in reversed(samples):
        if end - s["time"] > max_trim_sec:
            break
        if trimmed_end - start <= min_duration:
            break
        is_dead = s.get("is_loading_screen") or s["motion_score"] < static_motion_floor
        if not is_dead:
            break
        trimmed_end = s["time"]
    return start, round(trimmed_end, 2)


def audio_backed(start, end, audio_analysis, energy_mult=2.5):
    """Cheap cross-modal check for motion-only beats: is there at least
    one real loud audio transient inside this window, at the SAME bar
    (energy >= this video's own median * energy_mult) that
    transient_beats() itself requires to call something 'gunfire'?

    Real fix 2026-09-17: verified against real cached data that
    motion_beats() alone can't tell a real fight from someone clicking
    through Battle Pass / ranked-ladder / lobby screens — full-screen
    menu transitions produce the same kind of sustained, elevated
    frame-to-frame motion as real on-screen chaos does. But those menu
    clicks are audibly much quieter than a firefight (checked: ~0.02-0.09
    energy in a real menu-browsing window here vs. ~0.24-0.39 for a real
    gunfight in the SAME video). Requiring real loud audio alongside the
    visual spike is a much stronger signal than motion alone, and costs
    nothing extra to compute — the transient list is already cached.
    Videos with no audio track/analysis available don't get penalized for
    it (returns True) since this is a confirmation signal, not a
    requirement when it can't be checked at all."""
    if not audio_analysis:
        return True
    transients = audio_analysis.get("transients", [])
    if not transients:
        return True
    import statistics
    median_energy = statistics.median(t["energy"] for t in transients)
    floor = median_energy * energy_mult
    return any(start <= t["time"] <= end and t["energy"] >= floor for t in transients)


def build_word_boundary_index(kept_segments):
    """Flattens every word across all kept segments into one time-sorted
    list — the real data needed to keep clip boundaries from cutting
    someone off mid-word or mid-sentence, matching what real competing
    tools (vidIQ, Opus Clip) do. Whisper's word_timestamps=True already
    captures this per-word timing; this just makes it searchable."""
    words = []
    for seg in kept_segments:
        for w in seg.get("words", []):
            words.append(w)
    words.sort(key=lambda w: w["start"])
    return words


def snap_start_to_word_boundary(t, word_index, max_shift_sec=2.0):
    """Moves a proposed clip START time forward to the start of the
    nearest word at or after it, within a reasonable shift — never
    backward (that would just make the clip longer than requested), and
    capped so a genuinely isolated word far away doesn't drag the start
    time somewhere unreasonable."""
    if not word_index:
        return t
    best = t
    for w in word_index:
        if w["start"] >= t:
            if w["start"] - t <= max_shift_sec:
                best = w["start"]
            break
    return best


def snap_end_to_word_boundary(t, word_index, max_shift_sec=2.0):
    """Moves a proposed clip END time to the end of the word that's
    currently in progress at that point, if any — so a clip doesn't cut
    off mid-word. Only shifts forward (extends slightly), and only
    within a reasonable cap."""
    if not word_index:
        return t
    for w in word_index:
        if w["start"] < t < w["end"]:
            if w["end"] - t <= max_shift_sec:
                return w["end"]
            break
    return t


def candidate_windows(kept_segments, clip_length, duration, visual_analysis=None, audio_analysis=None, lead_in_sec=4.0):
    """One candidate window per tagged beat, centered on that beat,
    clamped to source bounds. Transcript-based beats (highlight/hook/etc)
    plus, when visual_analysis is provided, motion-based 'action' beats —
    visual activity spikes independent of what was said, so a genuinely
    silent action moment (a fight, a big on-screen event) still gets
    picked up instead of only reacting to hype words in the transcript.
    Plus, when audio_analysis is provided, sharp-attack audio transients
    (gunfire/explosions/impacts) — a distinct signal from visual motion
    or transcript hype words. Any candidate landing mostly on a loading
    screen is dropped regardless of source.

    Action/impact beats get a fixed lead-in (default 4s, within the
    3-5s range asked for) BEFORE the actual moment, rather than
    centering the whole clip on it — a gunshot/action spike is more
    watchable with a beat of buildup before it than with the moment
    landing dead-center and half the clip spent on the aftermath.

    Boundaries are snapped to real word edges (start/end) rather than
    left as raw arithmetic — the same "don't cut mid-sentence" real
    feature comparable clipping tools already have, made possible here
    since whisper's word-level timestamps are already captured."""
    word_index = build_word_boundary_index(kept_segments)
    candidates = []
    for i, seg in enumerate(kept_segments):
        tags = classify(seg, i, is_first=(i == 0))
        s = score(tags)
        if s == 0:
            continue
        mid = (seg["start"] + seg["end"]) / 2
        start = max(0.0, mid - clip_length / 2)
        end = min(duration, start + clip_length)
        start = max(0.0, end - clip_length)  # re-clamp if end hit the ceiling
        start = snap_start_to_word_boundary(start, word_index)
        end = snap_end_to_word_boundary(end, word_index)
        if is_mostly_loading_screen(start, end, visual_analysis):
            continue
        candidates.append({"start": start, "end": end, "score": s, "text": seg["text"]})

    def lead_in_window(moment_start):
        start = max(0.0, moment_start - lead_in_sec)
        end = min(duration, start + clip_length)
        start = max(0.0, end - clip_length)
        return start, end

    if visual_analysis:
        for beat in motion_beats(visual_analysis):
            start, end = lead_in_window(beat["start"])
            if is_mostly_loading_screen(start, end, visual_analysis):
                continue
            if audio_analysis and not audio_backed(start, end, audio_analysis):
                continue  # visual chaos with no real loud audio behind it — likely menu navigation, not a fight
            candidates.append({
                "start": start, "end": end, "score": score(beat["tags"]),
                "text": beat["text"],
                # real evidence for engagement_score() — see there.
                "motion_zscore": beat.get("motion_zscore"),
                "sustained_neighbors": beat.get("sustained_neighbors"),
            })

    if audio_analysis:
        # Real fix 2026-09-17: audio beats now already carry their own
        # genuine start/end span (see transient_beats in audio_analysis.py
        # — it merges nearby loud hits into one beat covering the actual
        # engagement). Previously this called lead_in_window(beat["start"])
        # for every beat, which threw away that real span and re-forced a
        # fixed clip_length window anchored on just one point — exactly
        # what cut real gunfights short / missed their start. A short
        # engagement is padded out to clip_length (symmetrically, so it
        # doesn't turn into an arbitrarily short render); a longer one is
        # kept in full rather than truncated, since preserving the whole
        # fight (including its ending / knockdown) is the actual point.
        for beat in transient_beats(audio_analysis):
            natural_span = beat["end"] - beat["start"]
            start, end = beat["start"], beat["end"]
            if end - start < clip_length:
                # short/isolated hit — pad up to a watchable minimum
                deficit = clip_length - (end - start)
                start = max(0.0, start - deficit / 2)
                end = min(duration, start + clip_length)
                start = max(0.0, end - clip_length)
            elif end - start > MAX_ENGAGEMENT_SEC:
                # a genuinely sprawling engagement (or several fights
                # merged by the generous MERGE_GAP_SEC) — trim symmetrically
                # around its center rather than always keeping the start,
                # so a long fight's real middle/end isn't the part that
                # gets cut.
                excess = (end - start) - MAX_ENGAGEMENT_SEC
                start = start + excess / 2
                end = start + MAX_ENGAGEMENT_SEC
            end = min(duration, end)
            if is_mostly_loading_screen(start, end, visual_analysis):
                continue
            candidates.append({
                "start": round(start, 2), "end": round(end, 2),
                "score": score(beat["tags"]), "text": beat["text"],
                # real evidence for engagement_score() — see there for how
                # each of these is actually used, not just carried along.
                "hit_count": beat.get("hit_count"),
                "peak_ratio": beat.get("peak_ratio"),
                "natural_span": round(natural_span, 2),
                "motion_elevation": motion_elevation(start, end, visual_analysis),
            })

    for c in candidates:
        c["start"], c["end"] = trim_dead_tail(c["start"], c["end"], visual_analysis)

    return candidates


def select_montage_segments(candidates, target_duration_sec, min_score_per_min=15.0,
                             max_segment_sec=90.0):
    """Real, permanent selection for montage mode: takes real candidate
    moments (already word-boundary-snapped, already loading-screen
    filtered — from candidate_windows()), applies the SAME real
    minimum-quality bar used in continuous mode (no dead content
    sneaking into a montage either), picks the highest-scoring
    NON-OVERLAPPING ones until the real target duration is reached, then
    re-orders them CHRONOLOGICALLY (not by score) so the final montage
    preserves real story flow — what actually happened first, second,
    third — instead of jumping around by how exciting each moment was."""
    def passes_threshold(c):
        dur_min = (c["end"] - c["start"]) / 60.0
        return c["score"] >= min_score_per_min * dur_min

    real_candidates = [c for c in candidates if passes_threshold(c)]
    real_candidates = [c for c in real_candidates if (c["end"] - c["start"]) <= max_segment_sec]
    real_candidates.sort(key=lambda c: c["score"], reverse=True)

    selected = []
    total = 0.0

    def overlaps(a, b):
        return a["start"] < b["end"] and b["start"] < a["end"]

    for c in real_candidates:
        if any(overlaps(c, s) for s in selected):
            continue
        dur = c["end"] - c["start"]
        if total + dur > target_duration_sec and selected:
            continue
        selected.append(c)
        total += dur
        if total >= target_duration_sec * 0.95:
            break

    selected.sort(key=lambda c: c["start"])
    return selected, total


def engagement_score(candidate, duration_sec=None):
    """A 0-100 heuristic engagement estimate, in the spirit of what
    'virality score' tools show — but honest about what it actually is:
    a weighted composite of signals we can actually measure, NOT a
    trained model calibrated against real retention/engagement data.
    Treat it as a relative ranking aid between your own clips, not a
    prediction of real-world performance.

    Real fix 2026-09-17: for audio-detected picks (the vast majority of
    this content — silent gameplay with no commentary), this used to be
    ~flat at 60-61 for every single one, because 40 of the 100 possible
    points came from spoken/caption text energy (word pace, "!"/"insane"/
    etc.) and these clips only ever carry a generic placeholder string
    ("(gunfire/impact detected)") with none of that — so real, meaningful
    differences between a huge firefight and a marginal one were entirely
    invisible in the score. When real per-event evidence is available
    (hit_count, peak_ratio, motion_elevation — see candidate_windows()),
    this now scores off THAT instead: how many loud hits, how sharp the
    loudest one was relative to this video's own baseline, whether the
    on-screen motion actually elevated too (an independent cross-check,
    not just louder audio over a static screen), and how much of the
    final clip is the real engagement versus padding. A genuinely dense,
    loud, motion-confirmed fight can now legitimately land in the 90s; a
    single marginal blip stays in the 40s-60s instead of both reading the
    same "61".
    """
    if candidate.get("motion_zscore") is not None:
        # Real fix 2026-09-17: motion-only beats (no audio evidence) used
        # to fall through to the generic tag-based formula below, which
        # gave every single one an identical ~46 regardless of whether it
        # was a genuine sustained visual event or (before motion_beats()
        # was fixed to require sustained neighbors) a one-frame scene cut.
        # Now scored on the beat's own real evidence: how far its peak
        # stood out from this video's own motion baseline, and how many
        # nearby samples were also elevated (sustained chaos, not a blip).
        z = candidate["motion_zscore"]
        sustained = candidate.get("sustained_neighbors", 0)

        # z=2 is motion_beats()'s own detection floor (barely qualifies);
        # z=6+ is a genuinely huge spike even by this video's own
        # standards.
        zscore_component = min(50, max(0.0, (z - 2) / 4 * 50))
        # more sustained neighbors = more confidence this is a real,
        # ongoing event rather than a single outsized frame.
        sustain_component = min(30, sustained * 10)
        # base credit for clearing detection at all (a bare-floor motion
        # beat with no other evidence still stays under QUALITY_FLOOR).
        total = 15 + zscore_component + sustain_component
        return round(max(0, min(100, total)))

    if candidate.get("hit_count") is not None:
        hit_count = candidate["hit_count"]
        peak_ratio = candidate.get("peak_ratio", 4.0)
        motion_elev = candidate.get("motion_elevation", 1.0)
        natural_span = candidate.get("natural_span", 0.0)

        hit_component = min(40, hit_count * 8)  # 1 hit=8 ... 5+ hits=40

        # ratio 4 is the detector's own floor (barely qualifies at all);
        # ratio 25+ is a real standout even among already-loud events.
        sharpness_component = min(30, max(0.0, (peak_ratio - 4) / 21 * 30))

        # 1.0x = no elevation over this video's own average motion;
        # 1.5x+ = strong independent confirmation this was real action,
        # not just a loud sound over a static screen.
        motion_component = min(20, max(0.0, (motion_elev - 1.0) * 40))

        # reward engagements that fill the clip on their own merit rather
        # than needing heavy padding to reach clip_length.
        fill_ratio = (natural_span / duration_sec) if duration_sec else 0.0
        clean_component = min(10, fill_ratio * 10)

        total = hit_component + sharpness_component + motion_component + clean_component
        return round(max(0, min(100, total)))

    tags_component = min(60, (candidate["score"] / 4.0) * 60)  # 0-60 from tag priority

    text = candidate.get("text", "")
    words = text.split()
    word_count = len(words)

    pace_component = 0.0
    if duration_sec and duration_sec > 0 and word_count > 0:
        wps = word_count / duration_sec  # words per second — faster/punchier delivery
        pace_component = min(20, wps * 8)  # ~2.5 wps (conversational) -> ~20, caps there

    energy_markers = ["!", "?", "no way", "insane", "crazy", "clutch", "wow", "omg"]
    energy_hits = sum(1 for m in energy_markers if m in text.lower())
    energy_component = min(20, energy_hits * 7)

    total = tags_component + pace_component + energy_component
    return round(max(0, min(100, total)))


HIGHLIGHT_SCORE = 3  # score() value when "highlight" tag is present — see PRIORITY

def pick_non_overlapping(candidates, count, bonus_cap=None):
    """Picks the top `count` non-overlapping windows, then — if bonus_cap
    is set — keeps grabbing additional pure-highlight (score==HIGHLIGHT_SCORE)
    windows beyond that count, since a strong kill/clutch/hype moment is
    worth clipping even if you only asked for N clips. Capped so a
    hype-heavy stream doesn't balloon into dozens of renders."""
    candidates.sort(key=lambda c: (-c["score"], -c.get("engagement_score", 0), c["start"]))
    picked = []
    for c in candidates:
        if any(not (c["end"] <= p["start"] or c["start"] >= p["end"]) for p in picked):
            continue
        picked.append(c)
        if len(picked) >= count:
            break

    if bonus_cap:
        for c in candidates:
            if len(picked) >= count + bonus_cap:
                break
            if c["score"] < HIGHLIGHT_SCORE:
                continue
            if any(not (c["end"] <= p["start"] or c["start"] >= p["end"]) for p in picked):
                continue
            c["bonus"] = True
            picked.append(c)

    picked.sort(key=lambda c: c["start"])
    return picked


def main():
    script_path, clip_length, clip_count, out_path = sys.argv[1:5]
    clip_length, clip_count = float(clip_length), int(clip_count)
    bonus_cap = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    visual_analysis_path = sys.argv[6] if len(sys.argv) > 6 else None
    audio_analysis_path = sys.argv[7] if len(sys.argv) > 7 else None

    script = json.load(open(script_path))

    visual_analysis = None
    if visual_analysis_path and os.path.exists(visual_analysis_path):
        try:
            data = json.load(open(visual_analysis_path))
            if "samples" in data:  # not an {"error": ...} fallback file
                visual_analysis = data
        except Exception:
            pass

    audio_analysis = None
    if audio_analysis_path and os.path.exists(audio_analysis_path):
        try:
            data = json.load(open(audio_analysis_path))
            if "transients" in data:
                audio_analysis = data
        except Exception:
            pass

    has_transcript = script.get("transcription_available")
    if not has_transcript and not visual_analysis and not audio_analysis:
        # real fix: this used to bail out completely whenever there was no
        # transcript, even when visual motion data COULD still pick good
        # clips (e.g. silent audio, or a transcription that failed) —
        # visual-only selection doesn't need a transcript at all, so only
        # give up when there's truly no signal of any kind
        json.dump({"clips": [], "note": "no transcript, visual, or audio analysis available — nothing to select from"},
                   open(out_path, "w"), indent=2)
        print(json.dumps({"clip_count": 0}))
        return

    kept = script.get("kept_segments", []) if has_transcript else []
    duration = script.get("source_duration_sec", 0)

    candidates = candidate_windows(kept, clip_length, duration, visual_analysis, audio_analysis)

    # Real fix 2026-09-17, per user request: score every candidate up
    # front (not just the ones that happened to get picked) and drop
    # anything below QUALITY_FLOOR before selection even runs. This is
    # what actually raises the bar rather than just measuring it — a
    # video with no engagement strong enough clears the floor now yields
    # fewer clips (or none) instead of padding out to clip_count/bonus_cap
    # with marginal single-hit blips.
    for c in candidates:
        c["engagement_score"] = engagement_score(c, duration_sec=c["end"] - c["start"])

    # Studio signals (chat spikes + HUD game events), if this job has them:
    # boost windows that contain a proven moment, and add windows for strong
    # moments the audio/visual pass missed entirely.
    signals_path = os.environ.get("STUDIO_SIGNALS") or os.path.join(os.path.dirname(os.path.abspath(script_path)), "signals.json")
    sig = Signals.load(signals_path) if Signals else None
    if sig:
        for m in sig.strong():
            if not any(c["start"] <= m.get("peak_t", m["end"]) <= c["end"] for c in candidates):
                ws, we = window_for(m, clip_length, duration)
                candidates.append({"start": ws, "end": we, "score": HIGHLIGHT_SCORE, "text": m["label"],
                                   "engagement_score": 0, "from_signal": True})
        for c in candidates:
            b, why = sig.bonus(c["start"], c["end"])
            if b:
                c["engagement_score"] = min(100, c["engagement_score"] + b)
                c["signal_bonus"], c["signal_reasons"] = b, why[:3]
                c["score"] = max(c["score"], HIGHLIGHT_SCORE) if b >= 15 else c["score"]
    below = [c for c in candidates if c["engagement_score"] < QUALITY_FLOOR]
    candidates = [c for c in candidates if c["engagement_score"] >= QUALITY_FLOOR]

    picked = pick_non_overlapping(candidates, clip_count, bonus_cap)
    if os.environ.get("CLIP_SELECT_FILL") == "1" and len(picked) < clip_count and duration > 0:
        picked = fill_windows(picked, clip_count, below, kept, duration, clip_length, visual_analysis, audio_analysis)

    clips = [
        {"id": f"clip{i+1:02d}", "start": c["start"], "end": c["end"],
         "score": c["score"], "bonus": c.get("bonus", False), "preview": c["text"][:80],
         "engagement_score": c["engagement_score"],
         **({"signal_bonus": c["signal_bonus"], "signal_reasons": c["signal_reasons"]} if c.get("signal_bonus") else {})}
        for i, c in enumerate(picked)
    ]
    bonus_count = sum(1 for c in clips if c["bonus"])
    json.dump({"clips": clips}, open(out_path, "w"), indent=2)
    print(json.dumps({"clip_count": len(clips), "bonus_count": bonus_count}))


if __name__ == "__main__":
    main()
