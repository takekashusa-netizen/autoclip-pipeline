"""Customer clip job, run on a free GitHub Actions runner (replaces the paid Railway "api" service).

Flow:  every 5 min (or when the site wakes it) the workflow proves who it is with a GitHub OIDC token
       and pulls signed tickets from takekash.com/api/engine-queue (no shared secret anywhere)
       -> this script: verify ticket -> download stream -> clip pipeline -> zip
       -> upload to the storage bucket -> 7-day presigned link -> HMAC-signed callback to the site.

Security:
  * The ticket is Ed25519-signed by the website; we verify it against the site's public key.
  * The callback is HMAC-SHA256 signed with a per-job key ("cbk") the site generated and put inside
    the signed ticket, so no long-lived engine secret exists anywhere.
  * Nothing customer-specific is printed: this repo's Actions logs are public.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import urllib.error
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SITE_PUBKEY_URL = os.environ.get("SITE_PUBKEY_URL", "https://takekash.com/api/pubkey")
SITE_CALLBACK_URL = os.environ.get("SITE_CALLBACK_URL", "https://takekash.com/api/clip-job-done")
SITE_QUEUE_URL = os.environ.get("SITE_QUEUE_URL", "https://takekash.com/api/engine-queue")
SITE_PROGRESS_URL = os.environ.get("SITE_PROGRESS_URL", "https://takekash.com/api/engine-progress")
TICKETS_FILE = os.path.join(ROOT, ".engine_tickets.json")
JID_RE = re.compile(r"^[a-z0-9]{8,40}$")
# Any filmed content, not just gaming: streams, presentations, meetings, sermons, webinars, interviews.
# Only well-known public video hosts that yt-dlp supports (keeps the runner from fetching arbitrary URLs).
HOST_RE = re.compile(r"^(www\.|m\.|clips\.|player\.|web\.|[a-z0-9-]+\.)?(twitch\.tv|kick\.com|youtube\.com|youtu\.be|"
                     r"vimeo\.com|facebook\.com|fb\.watch|instagram\.com|tiktok\.com|x\.com|twitter\.com|rumble\.com|"
                     r"dailymotion\.com|linkedin\.com|loom\.com|zoom\.us|streamable\.com|drive\.google\.com|"
                     r"dropbox\.com|dl\.dropboxusercontent\.com)$", re.I)
GAMING_HOSTS = re.compile(r"(^|\.)(twitch\.tv|kick\.com)$", re.I)
UPLOAD_KEY_RE = re.compile(r"^(?!clips/)(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
CONTENT_TYPES = {"podcast", "gaming", "irl"}   # pipeline modes; "podcast" = speech-led picking (talks, meetings, sermons, webinars)


def allowed_source(url):
    """True for a customer file already in our bucket (upload://key) or an https link on a known video host."""
    if url.startswith("upload://"):
        return bool(UPLOAD_KEY_RE.match(url[len("upload://"):]))
    u = urllib.parse.urlparse(url)
    return (u.scheme == "https" and bool(HOST_RE.match(u.hostname or "")) and not u.username and not u.password
            and len(url) <= 400)


def content_type_for(t):
    """Signed ticket's "ct" wins; otherwise Twitch/Kick links are gaming and everything else is speech-led."""
    ct = str(t.get("ct", "")).lower()
    if ct in CONTENT_TYPES:
        return ct
    url = str(t.get("url", ""))
    host = "" if url.startswith("upload://") else (urllib.parse.urlparse(url).hostname or "")
    return "gaming" if GAMING_HOSTS.search(host) else "podcast"
MAX_QUEUE_AGE = 60 * 60          # a runner may wait in queue; allow 1h from signing
DOWNLOAD_TTL = 7 * 24 * 3600     # S3 presign maximum


def log(msg):
    print(f"[customer-job] {msg}", flush=True)


def fail(msg, code=1):
    log(msg)
    sys.exit(code)


def site_pub():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    pinned = os.environ.get("SITE_PUBKEY")
    if pinned:
        raw = base64.b64decode(pinned)
    else:
        req = urllib.request.Request(SITE_PUBKEY_URL, headers={"User-Agent": "takekash-engine"})
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = base64.b64decode(json.loads(r.read().decode())["publicKey"])
    return Ed25519PublicKey.from_public_bytes(raw)


def verify_ticket(body, now=None):
    now = now or time.time()
    payload = base64.b64decode(body["ticket"], validate=True)
    site_pub().verify(base64.b64decode(body["sig"], validate=True), payload)   # raises on forgery
    t = json.loads(payload)
    if t.get("v") != 1 or not isinstance(t.get("iat"), (int, float)):
        raise ValueError("bad ticket")
    if t["iat"] > now + 60 or now - t["iat"] > MAX_QUEUE_AGE:
        raise ValueError("ticket expired")
    jid, url, clips, cbk = str(t.get("jid", "")), str(t.get("url", "")), t.get("clips"), t.get("cbk")
    if not JID_RE.match(jid) or not isinstance(clips, int) or not 1 <= clips <= 10:
        raise ValueError("bad ticket")
    if not isinstance(cbk, str) or len(base64.b64decode(cbk)) < 32:
        raise ValueError("ticket has no callback key")
    if not allowed_source(url):
        raise ValueError("unsupported link")
    return t


def bucket():
    import boto3
    from botocore.config import Config
    return boto3.client(
        "s3",
        endpoint_url=os.environ["BUCKET_ENDPOINT"],
        aws_access_key_id=os.environ["BUCKET_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["BUCKET_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("BUCKET_REGION", "auto"),
        config=Config(signature_version="s3v4", s3={"addressing_style": os.environ.get("BUCKET_ADDRESSING", "virtual")}),
    )


def already_done(s3, key):
    try:
        s3.head_object(Bucket=os.environ["BUCKET_NAME"], Key=key)
        return True
    except Exception:
        return False


def post_callback(cbk_b64, payload, tries=6):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    mac = hmac.new(base64.b64decode(cbk_b64), raw, hashlib.sha256).hexdigest()
    body = json.dumps({"payload": base64.b64encode(raw).decode(), "mac": mac}).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(SITE_CALLBACK_URL, data=body, method="POST",
                                         headers={"Content-Type": "application/json", "User-Agent": "takekash-engine"})
            with urllib.request.urlopen(req, timeout=20) as r:
                if 200 <= r.status < 300:
                    log("callback delivered")
                    return True
        except Exception as e:
            log(f"callback attempt {i + 1} failed: {type(e).__name__}")
        time.sleep(min(120, 5 * 2 ** i))
    return False


def oidc_token():
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=takekash-engine"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())["value"]


def poll():
    """Stdlib only, runs before any install: claims queued jobs and reports how many."""
    if os.environ.get("ENGINE_READY", "true") != "true":
        log("storage keys not set yet; leaving jobs queued")   # don't claim work we can't deliver
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a") as fh:
                fh.write("count=0\n")
        return
    req = urllib.request.Request(SITE_QUEUE_URL, data=b"{}", method="POST",
                                 headers={"Authorization": "Bearer " + oidc_token(), "Content-Type": "application/json",
                                          "User-Agent": "takekash-engine"})
    with urllib.request.urlopen(req, timeout=30) as r:
        tickets = json.loads(r.read().decode()).get("tickets", [])
    fd = os.open(TICKETS_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(tickets, fh)
    log(f"claimed {len(tickets)} job(s)")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write(f"count={len(tickets)}\n")


def make_clips(M, t, name, url, step):
    """Everything between "here is a link" and "here are the finished files". Shared with worker/selftest.py."""
    clips = t["clips"]
    files = []
    os.environ.update(NO_WATERMARK="1", STUDIO_NO_MARK="1", CLIP_SELECT_FILL="1", CLIP_SELECT_MAX_SEC="60")   # paid clips are clean; free ones get free_tag below
    ct, engine = content_type_for(t), os.environ.get("CUSTOMER_ENGINE", "auto")
    if engine == "crew" or (engine == "auto" and ct != "gaming"):   # talks: cuts on sentences, follows the speaker
        try:
            files = full_set(crew_clips(M, name, url, clips, step), clips)
        except Exception as e:
            log(f"crew engine fell back to classic: {type(e).__name__}")
            files = []
    if not files:
        try:
            M._background_clip_run_from_url(name, url, os.environ.get("CUSTOMER_FORMAT", "customer-clip"),
                                            int(os.environ.get("CUSTOMER_CLIP_LENGTH", "45")), clips, True, content_type_for(t),
                                            ("--auto-approve", "--bonus-clips", "0"))   # nobody is here to approve step 4; a business clip's review happens after
            if os.path.exists(os.path.join(M.PROJECTS, name, "raw", "source.mp4")):
                step("downloaded")
            files = M._clip_outputs(name)
            from worker import customer_captions
            log(f"captions on {customer_captions.burn_all(files, M.PROJECTS)}/{len(files)} clip(s)")
        except Exception as e:
            log(f"pipeline crashed: {type(e).__name__}")
            files = []
    return files


def run_ticket(body):
    try:
        t = verify_ticket(body)
    except Exception as e:
        log(f"rejected ticket: {type(e).__name__}: {e}")   # no callback: unverified input
        return False
    jid, url, clips, cbk = t["jid"], t["url"], t["clips"], t["cbk"]
    print(f"::add-mask::{url}", flush=True)                  # keep the customer's link out of public logs
    log(f"job {jid}: {clips} clip(s)")

    s3 = bucket()
    upload_key = url[len("upload://"):] if url.startswith("upload://") else None
    if upload_key:                                         # customer's own file, already in our bucket
        url = s3.generate_presigned_url("get_object", Params={"Bucket": os.environ["BUCKET_NAME"], "Key": upload_key}, ExpiresIn=6 * 3600)
        print(f"::add-mask::{url}", flush=True)
    key = f"clips/{jid}.zip"
    reason = ""
    if already_done(s3, key):
        log("already uploaded (re-run); re-sending callback")
        delivered = int(s3.head_object(Bucket=os.environ["BUCKET_NAME"], Key=key).get("Metadata", {}).get("clips", "0"))
    else:
        from web import main as M
        name = f"cust_{jid}"
        progress(cbk, jid, "started", f"run {os.environ.get('GITHUB_RUN_ID', '?')}")
        files = make_clips(M, t, name, url, lambda step, d="": progress(cbk, jid, step, d))
        if files and t.get("wm"):                       # free-trial job: tag clips so every repost advertises takekash.com
            from worker import free_tag
            tagged = sum(free_tag.stamp(f) for f in files)
            log(f"free tag on {tagged}/{len(files)} clip(s)")
        delivered = len(files)
        if not files:
            got = os.path.exists(os.path.join(M.PROJECTS, name, "raw", "source.mp4"))
            log("no clips: the video downloaded but clipping failed" if got else "no clips: the download failed")
            reason = why_failed(M, name)
        progress(cbk, jid, "clipped" if files else "note", f"{delivered} clip(s)" if files else "pipeline produced no clips")
        if files:
            zpath = os.path.join(ROOT, f"{jid}.zip")
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_STORED) as zf:
                for i, f in enumerate(files, start=1):
                    zf.write(f, arcname=f"takekash_clip_{i:02d}.mp4")
            s3.upload_file(zpath, os.environ["BUCKET_NAME"], key,
                           ExtraArgs={"ContentType": "application/zip", "Metadata": {"clips": str(delivered)},
                                      "ContentDisposition": 'attachment; filename="takekash_clips.zip"'})
            os.remove(zpath)
            log(f"uploaded {delivered} clip(s)")
            if upload_key:                                 # source no longer needed: don't keep customers' files
                try:
                    s3.delete_object(Bucket=os.environ["BUCKET_NAME"], Key=upload_key)
                except Exception as e:
                    log(f"source cleanup skipped: {type(e).__name__}")
            progress(cbk, jid, "uploaded")

    payload = {"v": 1, "jid": jid, "status": "done" if delivered else "failed", "delivered": delivered, "iat": int(time.time())}
    if reason:
        payload["reason"] = reason
    if delivered:
        payload["download"] = s3.generate_presigned_url("get_object", Params={"Bucket": os.environ["BUCKET_NAME"], "Key": key},
                                                        ExpiresIn=DOWNLOAD_TTL)
    return post_callback(cbk, payload)


def pick_for_customer(clips, want):
    """Customer jobs have no owner gate: the customer approves by receiving them. Best first: the Judge's review
    queue, then held, then rejected (their own content; profanity is bleeped at render), never worker errors."""
    rank = {"queued": 0, "held": 1, "rejected": 2}
    ok = [c for c in clips if c.get("status") in rank]
    ok.sort(key=lambda c: (rank[c["status"]], -((c.get("judge") or {}).get("score") or 0)))
    return [c["id"] for c in ok[:want]]


def crew_clips(M, name, url, want, step):
    """CUSTOMER_ENGINE=crew: download -> Clip Crew plan (lead + Judge with its fix loop) -> auto-approve the best
    `want` clips -> render. Returns the final files, or [] so the classic engine takes over."""
    from agents import orchestrator
    ok, _ = M._fetch_url(name, url)
    src = os.path.join(M.PROJECTS, name, "raw", "source.mp4")
    if not ok or not os.path.exists(src):
        return []
    step("downloaded")
    data = orchestrator.plan(src, name, n=want, framing="auto")
    ids = pick_for_customer(data["clips"], want)
    if not ids:
        return []
    orchestrator.approve(name, only=ids)
    step("planned", f"{len(ids)} clip(s) picked by the crew")
    return orchestrator.render(name)["rendered"]


def full_set(files, want, lo=8, hi=90):
    """The crew's clips only when it made every clip asked for at a postable length; [] sends the job to the classic engine."""
    from studio.common import probe
    ok = [f for f in files if lo <= probe(f)["duration"] <= hi]
    return ok if len(ok) >= want else []


def why_failed(M, name):
    """The pipeline's own error, for the signed callback only (the owner's email). Never print it: logs are public."""
    try:
        err = json.load(open(os.path.join(M.PROJECTS, name, "job.json"))).get("error")
    except Exception:
        return ""
    lines = [x.strip() for x in str(err or "").splitlines() if x.strip(" ^~|")]
    return " | ".join(lines[-3:])[-400:]


def progress(cbk_b64, jid, step, detail=""):
    """Best-effort live step report to the site (same per-job HMAC as the final callback)."""
    try:
        raw = json.dumps({"v": 1, "jid": jid, "step": step, "detail": detail[:200], "iat": int(time.time())}, separators=(",", ":")).encode()
        mac = hmac.new(base64.b64decode(cbk_b64), raw, hashlib.sha256).hexdigest()
        body = json.dumps({"payload": base64.b64encode(raw).decode(), "mac": mac}).encode()
        req = urllib.request.Request(SITE_PROGRESS_URL, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "takekash-engine"})
        urllib.request.urlopen(req, timeout=15).close()
    except urllib.error.HTTPError as e:                     # say which answer the site gave, so failures can be fixed
        log(f"progress '{step}' not recorded: HTTP {e.code}")
    except Exception as e:
        log(f"progress '{step}' not recorded: {type(e).__name__}")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "poll":
        return poll()
    tickets = json.load(open(TICKETS_FILE)) if os.path.exists(TICKETS_FILE) else []
    if os.environ.get("TICKET") and os.environ["TICKET"] not in ("{}", "null", ""):
        tickets.append(json.loads(os.environ["TICKET"]))      # direct ticket (manual re-run)
    failed = sum(0 if run_ticket(t) else 1 for t in tickets)
    if failed:
        fail(f"{failed} job(s) did not complete", code=3)


if __name__ == "__main__":
    main()
