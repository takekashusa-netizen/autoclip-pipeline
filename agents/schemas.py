"""Strict data contracts between agents. Every handoff is validated here, so a bad timestamp, a missing
score or a model's freeform answer fails loudly at the boundary instead of breaking a render later.
Plain-Python validators (no extra dependency); each returns the cleaned object or raises SchemaError."""

FAILURE_CODES = ("NONE", "WEAK_HOOK", "SLOW_START", "MID_SENTENCE_CUT", "MISSING_CONTEXT", "TOO_LONG",
                 "TOO_SHORT", "BAD_PACING", "COMPLIANCE_RISK", "WORKER_ERROR")
DECISIONS = ("APPROVE", "REVISE", "REJECT")
ARCHETYPES = ("curiosity_gap", "contrarian_claim", "high_emotion", "tactical_framework", "story_payoff", "gameplay_peak")


class SchemaError(ValueError):
    pass


def _need(d, key, typ, name):
    if not isinstance(d, dict) or key not in d or not isinstance(d[key], typ) or isinstance(d[key], bool) and typ is not bool:
        raise SchemaError(f"{name}.{key} missing or not {getattr(typ, '__name__', typ)}")
    return d[key]


def task(t, duration):
    """Orchestrator -> Clipper"""
    _need(t, "id", str, "task")
    a, b = float(_need(t, "src_in", (int, float), "task")), float(_need(t, "src_out", (int, float), "task"))
    if not (0 <= a < b <= duration + 0.05):
        raise SchemaError(f"task {t['id']}: window {a}-{b}s outside source 0-{duration:.2f}s")
    if t.get("archetype") not in ARCHETYPES:
        raise SchemaError(f"task {t['id']}: archetype {t.get('archetype')!r} not in {ARCHETYPES}")
    _need(t, "instructions", dict, "task")
    return t


def clip_result(r):
    """Clipper -> Judge"""
    for k, typ in (("id", str), ("clip", str), ("duration", (int, float)), ("words", int)):
        _need(r, k, typ, "clip_result")
    if r["words"] and not r.get("cutlist"):
        raise SchemaError(f"clip_result {r['id']}: speech present but no cut list")
    return r


def verdict(v):
    """Judge -> Orchestrator / owner"""
    _need(v, "score", int, "verdict")
    if not 0 <= v["score"] <= 100:
        raise SchemaError("verdict.score out of 0-100")
    if v.get("decision") not in DECISIONS:
        raise SchemaError(f"verdict.decision {v.get('decision')!r}")
    codes = _need(v, "failure_codes", list, "verdict")
    bad = [c for c in codes if c not in FAILURE_CODES]
    if bad or not codes:
        raise SchemaError(f"verdict.failure_codes invalid: {codes}")
    _need(v, "parts", dict, "verdict")
    return v


LEAD_PICKS = {   # JSON schema the lead model must answer with (forced tool call)
    "type": "object", "required": ["picks", "reason"],
    "properties": {
        "reason": {"type": "string"},
        "picks": {"type": "array", "items": {
            "type": "object", "required": ["i", "title", "archetype", "caption_hook", "goal"],
            "properties": {"i": {"type": "integer"}, "title": {"type": "string"},
                           "archetype": {"type": "string", "enum": list(ARCHETYPES)},
                           "caption_hook": {"type": "string", "description": "max 6 words for the top-of-frame hook"},
                           "goal": {"type": "string"}}}}}}

REVIEW = {
    "type": "object", "required": ["flags", "note"],
    "properties": {"flags": {"type": "array", "items": {"type": "string", "enum": [
        "misleading_out_of_context", "defamation_risk", "unsafe", "no_payoff", "needs_context", "none"]}},
        "note": {"type": "string"}}}
