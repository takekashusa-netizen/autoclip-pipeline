"""TakeKash Clip Crew: role-based agents that turn one long video into approved, posted, tracked Shorts.

  Scout       what to clip for: trending games/topics + what has worked on our channels (learned weights)
  Orchestrator  lead agent: reads the timestamped transcript, decides how many clips, delegates windows
  Clipper     worker: cuts the 9:16 segment, slices word timings, writes captions, plans the tightened cut
  Judge       scores hook, pacing and compliance on strict rules; fails anything below the gate
  Poster      SEO pack + scheduled posting, only for clips the owner approved and rendered
  Accountant  joins posted clips to real views and feeds the result back to Scout and Judge

Nothing renders or posts until the owner approves the plan (fingerprint lock, same as studio tighten).
State for every run lives in projects/<job>/crew/board.json (the shared blackboard).
"""
