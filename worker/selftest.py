"""Run the customer engine on one of our own videos, with no customer, no email and no storage.
Actions -> engine-selftest -> Run workflow -> paste a link. The clips land on the run page. Exits 1 when it can't deliver them."""
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from worker.actions_customer_job import allowed_source, make_clips, why_failed


def main(url, want=3):
    if not allowed_source(url) or url.startswith("upload://"):
        sys.exit("unsupported link")
    from web import main as M
    name, out = "cust_selftest", os.path.join(ROOT, "selftest-out")
    files = make_clips(M, {"url": url, "clips": want}, name, url, lambda s, d="": print("step:", s, d, flush=True))
    os.makedirs(out, exist_ok=True)
    for i, f in enumerate(files, 1):
        shutil.copy(f, os.path.join(out, f"clip_{i:02d}.mp4"))
    print(f"{len(files)} of {want} clips")
    if len(files) < want:
        sys.exit("FAILED: " + (why_failed(M, name) or "no reason recorded"))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3)
