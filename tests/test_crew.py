"""Clip Crew: role agents, schemas, Judge codes + fix loop, owner approval gate, posting, learning loop.
Synthetic media only; runs offline (no model calls)."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["CREW_NO_LLM"] = "1"
from agents import accountant, board, judge, llm, orchestrator, poster, schemas, scout, signals  # noqa: E402
from studio.common import StudioError, probe  # noqa: E402

LINES = [  # (start, sentence) ~ a 120 s talking stream
    (1.0, "Okay so we are loading in right now."), (4.0, "This lobby looks pretty normal today."),
    (8.0, "Why did nobody see this coming?"), (11.0, "I had three kills in ten seconds!"),
    (15.0, "The whole squad was rushing the roof."), (19.0, "I just held the angle and waited."),
    (23.0, "Then the last guy jumped down."), (27.0, "And that was the whole game right there."),
    (31.0, "We go again next round."), (34.0, "Okay chat let me read some messages."),
    (60.0, "What is the best loadout for Warzone right now?"), (64.0, "Honestly the secret is the sniper support build."),
    (68.0, "Nobody uses it but it is insane."), (72.0, "Two shots and they are down every time."),
    (76.0, "Try it tonight and tell me."), (80.0, "That is the real meta."), (84.0, "Alright back in the queue."),
    (88.0, "We will see how this goes."), (92.0, "Here we go."),
]


def words_for(lines):
    out = []
    for st, s in lines:
        t = st
        for w in s.split():
            out.append({"start": round(t, 2), "end": round(t + 0.28, 2), "word": w}); t += 0.32
    return out


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    d = tmp_path_factory.mktemp("crew")
    v = str(d / "stream.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=100",
                    "-f", "lavfi", "-i", "sine=f=220:d=100", "-filter_complex",
                    "[1:a]volume='if(between(t,11,13)+between(t,68,70),1.0,0.08)':eval=frame[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", v],
                   check=True, capture_output=True)
    return v


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(board, "ROOT", str(tmp_path))
    monkeypatch.setattr(scout, "LEARN", str(tmp_path / "data" / "crew_learning.json"))
    monkeypatch.setattr(accountant, "LEARN", str(tmp_path / "data" / "crew_learning.json"))
    monkeypatch.setattr(accountant, "ROOT", str(tmp_path))
    monkeypatch.setattr(orchestrator, "LABELS", str(tmp_path / "data" / "crew_labels.jsonl"))
    monkeypatch.setenv("STUDIO_NO_MARK", "1")
    return tmp_path


def test_schemas_reject_bad_handoffs():
    good = {"id": "c1", "src_in": 1.0, "src_out": 30.0, "archetype": "curiosity_gap", "instructions": {}}
    assert schemas.task(good, 60)
    with pytest.raises(schemas.SchemaError):
        schemas.task({**good, "src_out": 99}, 60)                     # outside the source
    with pytest.raises(schemas.SchemaError):
        schemas.task({**good, "archetype": "vibes"}, 60)
    with pytest.raises(schemas.SchemaError):
        schemas.verdict({"score": 70, "decision": "MAYBE", "failure_codes": ["NONE"], "parts": {}})
    with pytest.raises(schemas.SchemaError):
        schemas.verdict({"score": 70, "decision": "APPROVE", "failure_codes": ["LOL"], "parts": {}})


def test_fix_loop_is_deterministic():
    from studio import tighten
    sents = tighten.sentences(words_for(LINES))
    t = {"id": "c", "src_in": 0.85, "src_out": 70.0, "bounds": {}, "archetype": "story_payoff", "instructions": {}}
    f = orchestrator._fix(t, {"TOO_LONG"}, sents, 100, "shorts")
    assert f and f["src_out"] - f["src_in"] <= 60
    f2 = orchestrator._fix({**t, "src_out": 13.0}, {"SLOW_START"}, sents, 100, "shorts")
    assert f2["src_in"] > t["src_in"]                                   # dropped the slow first sentence
    assert orchestrator._fix(t, {"TOO_LONG"}, [], 100, "shorts") is None


def test_signals_and_scout(src):
    en = signals.energy(src)
    assert any(10 <= s["t"] <= 13.5 for s in en["spikes"]) and any(67 <= s["t"] <= 70.5 for s in en["spikes"])
    assert signals.snap_to_scene(10.2, [10.0]) == 10.0 and signals.snap_to_scene(11.0, [10.0]) == 11.0
    b = scout.brief(words_for(LINES))
    assert "Call of Duty: Warzone" in [g["game"] for g in b["games"]]


def test_lead_model_cannot_invent_timestamps(monkeypatch):
    cands = [{"src_in": 1.0, "src_out": 30.0, "score": 5, "archetype": "curiosity_gap", "excerpt": "x"},
             {"src_in": 20.0, "src_out": 50.0, "score": 4, "archetype": "story_payoff", "excerpt": "y"}]
    ans = {"reason": "r", "picks": [{"i": 7, "title": "made up", "archetype": "curiosity_gap", "caption_hook": "a", "goal": "g"},
                                    {"i": 0, "title": "real", "archetype": "curiosity_gap", "caption_hook": "a b c d e f g h", "goal": "g"},
                                    {"i": 1, "title": "overlaps", "archetype": "story_payoff", "caption_hook": "", "goal": ""}]}
    monkeypatch.setattr(llm, "ask", lambda *a, **k: (ans, {"model": "m", "in": 100, "out": 20}))
    usage = []
    out, _ = orchestrator._lead(cands, 3, {"topics": [], "games": [], "boost_words": []}, usage)
    assert [w["src_in"] for w in out] == [1.0]                          # index 7 ignored, overlap dropped
    assert len(out[0]["caption_hook"].split()) == 6 and usage[0]["in"] == 100


@pytest.mark.budget(300)
def test_crew_end_to_end(src, sandbox):
    job = "crewtest"
    d = orchestrator.plan(src, job, words=words_for(LINES), platform="shorts", framing="center")
    assert d["status"] == "awaiting_approval" and d["clips"]
    for c in d["clips"]:
        assert c["status"] in {"queued", "held", "rejected", "error"}
        if c["status"] != "error":
            schemas.verdict(c["judge"])
            assert os.path.exists(c["clip"]) and probe(c["clip"])["width"] == 1080
            assert c["storyboard"] and os.path.exists(c["storyboard"])
            assert len(c["history"]) <= orchestrator.MAX_REVISIONS + 1
    assert any(c["status"] == "queued" for c in d["clips"]), [(c["id"], c["judge"]) for c in d["clips"]]
    assert os.path.exists(d["approval_sheet"])
    with pytest.raises(StudioError):
        orchestrator.render(job)                                        # owner has not approved
    pick = next(c["id"] for c in d["clips"] if c["status"] == "queued")
    assert orchestrator.approve(job, only=[pick])["approved"] == 1
    labels = [json.loads(x) for x in open(orchestrator.LABELS)]
    assert any(l["label"] == "owner_approved" and l["clip"] == pick for l in labels)
    r = orchestrator.render(job)
    assert len(r["rendered"]) == 1 and not r["errors"]
    fin = probe(r["rendered"][0])
    assert (fin["width"], fin["height"]) == (1080, 1920) and fin["duration"] > 5
    p = poster.post(job)                                                # dry run
    assert {x["platform"] for x in p["posts"]} == {"youtube", "tiktok", "instagram"} and not p["live"]
    assert all(1 <= len(x["hashtags"]) for x in p["posts"])
    title = p["posts"][0]["title"]
    rep = accountant.report(job, metrics={title: {"views": 5000, "hold_3s": 0.7, "shares": 4}})
    assert rep["with_metrics"] >= 1
    lw = json.load(open(scout.LEARN))
    assert lw["runs"] == 1 and lw["examples"] and "owner" in lw


def test_judge_zero_tolerance_and_codes(src, sandbox, tmp_path):
    from agents import clipper
    w = [{"start": 1.0 + 0.3 * i, "end": 1.25 + 0.3 * i, "word": x} for i, x in
         enumerate("why is this retarded guy camping here?".split())]
    t = {"id": "c1", "src_in": 0.0, "src_out": 8.0, "archetype": "curiosity_gap", "instructions": {"cold_open": True}}
    res = clipper.run(t, src, w, str(tmp_path / "j"))
    v = judge.score({**res, "bounds": {"start_ok": True, "end_ok": True}})
    assert v["decision"] == "REJECT" and "COMPLIANCE_RISK" in v["failure_codes"]
    assert "TOO_SHORT" in v["failure_codes"]


def test_mcp_lists_crew_tools():
    r = subprocess.run([sys.executable, os.path.join(ROOT, "mcp_server.py")], input=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n", capture_output=True, text=True, timeout=20)
    names = {t["name"] for t in json.loads(r.stdout)["result"]["tools"]}
    assert {"crew_plan", "crew_status", "crew_approve", "crew_render", "crew_post", "crew_report"} <= names
    assert "opus" not in open(os.path.join(ROOT, "mcp_server.py")).read().lower()


def test_customer_pick_order():
    from worker.actions_customer_job import pick_for_customer
    cl = [{"id": "a", "status": "rejected", "judge": {"score": 90}}, {"id": "b", "status": "held", "judge": {"score": 62}},
          {"id": "c", "status": "queued", "judge": {"score": 75}}, {"id": "d", "status": "error"},
          {"id": "e", "status": "queued", "judge": {"score": 95}}]
    assert pick_for_customer(cl, 3) == ["e", "c", "b"] and pick_for_customer(cl, 9) == ["e", "c", "b", "a"]


@pytest.mark.budget(300)
def test_customer_engine_crew(src, sandbox):
    import shutil
    import types
    from worker.actions_customer_job import crew_clips
    proj = sandbox / "projects"

    def fetch(job, url):
        d = proj / job / "raw"; d.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, d / "source.mp4")
        (d / "source.words.json").write_text(json.dumps(words_for(LINES)))
        return True, "ok"
    M = types.SimpleNamespace(PROJECTS=str(proj), _fetch_url=fetch)
    steps = []
    files = crew_clips(M, "cust_x", "https://example.com/v", 1, lambda s, d="": steps.append(s))
    assert len(files) == 1 and probe(files[0])["height"] == 1920 and steps[:2] == ["downloaded", "planned"]
