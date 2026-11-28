#!/usr/bin/env python3
"""TakeKash Clip Crew — role-based agents from one long video to posted, tracked Shorts.

  python3 crew.py plan VIDEO --job JOB [--clips N] [--words W.json] [--platform shorts|tiktok|instagram]
                  [--framing auto|center|speaker] [--title "stream title"]
        Scout -> Orchestrator -> Clipper workers -> Judge (bounded fix loop) -> review queue (APPROVAL.md)
  python3 crew.py status JOB
  python3 crew.py approve JOB [--only clip01,clip03] [--include-held]     owner decision (labels stored)
  python3 crew.py render JOB                                              approved clips only
  python3 crew.py post JOB [--live] [--platforms youtube,tiktok,instagram] dry run unless --live
  python3 crew.py report JOB [--refresh] [--metrics metrics.json]         Accountant -> learning file
        metrics.json (any export, matched by post title):
          {"<title>": {"views": 1200, "hold_3s": 0.71, "avg_pct_viewed": 64, "shares": 9, "ctr": 0.05}}
  python3 crew.py scout VIDEO [--words W.json]                            brief only

Same actions are MCP tools in mcp_server.py (crew_plan, crew_status, crew_approve, crew_render, crew_post,
crew_report), so Claude can drive batch cuts while the owner keeps final creative approval."""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from agents import accountant, orchestrator, poster, scout  # noqa: E402
from agents.board import Board  # noqa: E402
from studio.common import StudioError, load_words  # noqa: E402


def summary(job):
    b = Board(job).data
    return {"job": job, "status": b.get("status"), "approval_sheet": b.get("approval_sheet"),
            "tokens": orchestrator.tokens(Board(job)),
            "clips": [{"id": c["id"], "status": c["status"], "score": (c.get("judge") or {}).get("score"),
                       "decision": (c.get("judge") or {}).get("decision"), "codes": (c.get("judge") or {}).get("failure_codes"),
                       "title": c.get("title"), "archetype": c.get("archetype"), "src": [c.get("src_in"), c.get("src_out")],
                       "storyboard": c.get("storyboard"), "final": c.get("final"), "error": c.get("error")}
                      for c in b.get("clips", [])],
            "log_tail": b.get("log", [])[-12:]}


def main(argv=None):
    p = argparse.ArgumentParser(description="TakeKash Clip Crew")
    s = p.add_subparsers(dest="cmd", required=True)
    pl = s.add_parser("plan"); pl.add_argument("video"); pl.add_argument("--job", required=True)
    pl.add_argument("--clips", type=int); pl.add_argument("--words"); pl.add_argument("--title", default="")
    pl.add_argument("--platform", default="shorts", choices=["shorts", "tiktok", "instagram"])
    pl.add_argument("--framing", default="auto", choices=["auto", "center", "speaker"]); pl.add_argument("--workers", type=int, default=4)
    st = s.add_parser("status"); st.add_argument("job")
    ap = s.add_parser("approve"); ap.add_argument("job"); ap.add_argument("--only"); ap.add_argument("--include-held", action="store_true")
    rd = s.add_parser("render"); rd.add_argument("job")
    po = s.add_parser("post"); po.add_argument("job"); po.add_argument("--live", action="store_true"); po.add_argument("--platforms")
    rp = s.add_parser("report"); rp.add_argument("job"); rp.add_argument("--metrics"); rp.add_argument("--refresh", action="store_true", help="pull fresh YouTube stats first (Mac, youtube_token.pickle)")
    sc = s.add_parser("scout"); sc.add_argument("video", nargs="?"); sc.add_argument("--words"); sc.add_argument("--title", default="")
    a = p.parse_args(argv)
    try:
        if a.cmd == "plan":
            words = json.load(open(a.words)) if a.words else None
            orchestrator.plan(a.video, a.job, words=words, n=a.clips, platform=a.platform, workers=a.workers,
                              title=a.title, framing=a.framing)
            out = summary(a.job)
        elif a.cmd == "status":
            out = summary(a.job)
        elif a.cmd == "approve":
            out = orchestrator.approve(a.job, only=a.only.split(",") if a.only else None, include_held=a.include_held)
        elif a.cmd == "render":
            out = orchestrator.render(a.job)
        elif a.cmd == "post":
            out = poster.post(a.job, live=a.live, platforms=a.platforms.split(",") if a.platforms else None)
        elif a.cmd == "report":
            if a.refresh:
                import subprocess
                if os.path.exists(os.path.join(ROOT, "youtube_token.pickle")):
                    subprocess.run([sys.executable, os.path.join(ROOT, "fetch_youtube_stats.py")], cwd=ROOT, timeout=300)
                else:
                    print("note: no youtube_token.pickle here; using the last yt_video_stats.json", file=sys.stderr)
            out = accountant.report(a.job, json.load(open(a.metrics)) if a.metrics else None)
        else:
            words = json.load(open(a.words)) if a.words else (load_words(a.video) if a.video else [])
            out = scout.brief(words, a.title)
    except StudioError as e:
        print(json.dumps({"error": str(e)})); return 2
    print(json.dumps(out, indent=2, default=str)); return 0


if __name__ == "__main__":
    sys.exit(main())
