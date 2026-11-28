"""Mac side of the Clip Crew review queue: push builds a safe payload, a decision approves/renders exactly the
owner's picks, and the Mac worker runs crew sync even before storage keys exist."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from worker import crew_sync, mac_customer_job  # noqa: E402


def test_push_sends_changed_boards_once(tmp_path, monkeypatch):
    job = tmp_path / "projects" / "s1" / "crew"; job.mkdir(parents=True)
    (job / "board.json").write_text(json.dumps({"status": "awaiting_approval", "clips": []}))
    calls = []
    monkeypatch.setattr(crew_sync, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(crew_sync, "payload", lambda j: ({"status": "x", "clips": []}, {}))
    monkeypatch.setattr(crew_sync, "_api", lambda body, tok, site=None: calls.append(body) or {"ok": True})
    assert crew_sync.push("tok", root=str(tmp_path)) == ["s1"]
    assert crew_sync.push("tok", root=str(tmp_path)) == []                  # unchanged board: not re-sent
    (job / "board.json").write_text(json.dumps({"status": "approved", "clips": []}))
    assert crew_sync.push("tok", root=str(tmp_path)) == ["s1"] and len(calls) == 2


def test_apply_approves_only_the_owner_picks(monkeypatch):
    from agents import orchestrator, poster
    seen = {}
    monkeypatch.setattr(orchestrator, "approve", lambda job, only=None, include_held=False: seen.update(only=only) or {"clips": only})
    monkeypatch.setattr(orchestrator, "render", lambda job: {"rendered": ["/x/clip01.final.mp4"], "errors": {}})
    monkeypatch.setattr(poster, "post", lambda job, live=False, platforms=None: seen.update(live=live) or {"posts": [1, 2, 3]})
    r = crew_sync.apply({"job": "s1", "approve": ["clip01"], "post": False})
    assert seen == {"only": ["clip01"], "live": False} and r["rendered"] == ["clip01.final.mp4"] and r["posted"] == 3


def test_mac_worker_runs_crew_sync_without_storage_keys(monkeypatch, tmp_path):
    for k in mac_customer_job.REQUIRED:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TAKEKASH_TOKEN", "tok")
    monkeypatch.setattr(mac_customer_job, "ENV_FILE", str(tmp_path / "none.env"))
    ran = []
    monkeypatch.setattr(crew_sync, "once", lambda: ran.append(1) or 0)
    assert mac_customer_job.once() == 2 and ran == [1]


def test_key_expiry_is_read_from_the_signed_key():
    import base64
    body = base64.urlsafe_b64encode(json.dumps({"e": "o@x.com", "x": 1800000000000}).encode()).decode().rstrip("=")
    assert crew_sync.key_expires(body + ".sig") == 1800000000000 and crew_sync.key_expires("junk") is None
