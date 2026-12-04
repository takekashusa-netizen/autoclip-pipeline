"""Which customer links the clip engine accepts, and which clip-picking mode each one gets.
Run: python3 tests/test_customer_sources.py   (also collected by pytest)"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from worker.actions_customer_job import allowed_source, content_type_for

ACCEPT = [
    "https://www.twitch.tv/videos/123",
    "https://kick.com/gtaxzombies/videos/abc",
    "https://www.youtube.com/watch?v=abc",
    "https://youtu.be/abc",
    "https://vimeo.com/12345",                       # presentations, agencies
    "https://player.vimeo.com/video/12345",
    "https://www.facebook.com/citycouncil/videos/1",  # public meetings, churches
    "https://fb.watch/abc",
    "https://www.linkedin.com/posts/talk-1",          # webinars, keynotes
    "https://www.loom.com/share/abc",
    "https://us02web.zoom.us/rec/share/abc",          # recorded calls and classes
    "https://drive.google.com/file/d/abc/view",
    "https://www.dropbox.com/s/abc/talk.mp4?dl=1",      # site already accepts Dropbox links
    "https://dl.dropboxusercontent.com/s/abc/talk.mp4",
    "https://www.tiktok.com/@x/video/1",
    "https://rumble.com/v1-abc.html",
    "upload://uploads/2026/12/talk.mp4",              # customer's own file in our bucket
]
REJECT = [
    "http://www.twitch.tv/videos/1",
    "https://evil.com/x",
    "https://user:pw@twitch.tv/x",
    "file:///etc/passwd",
    "https://twitch.tv.evil.com/x",
    "https://169.254.169.254/latest",
    "https://vimeo.com.evil.com/1",
    "https://" + "a" * 400 + ".youtube.com/x",
    "upload://clips/someone-elses.zip",               # never let a ticket point at delivered clips
    "upload://../secrets",
    "upload://uploads/../../x",
    "upload://",
]


def test_accepts_any_filmed_content_host():
    for url in ACCEPT:
        assert allowed_source(url), url


def test_rejects_unsafe_links():
    for url in REJECT:
        assert not allowed_source(url), url


def test_content_type():
    assert content_type_for({"url": "https://www.twitch.tv/videos/1"}) == "gaming"
    assert content_type_for({"url": "https://kick.com/x/videos/1"}) == "gaming"
    assert content_type_for({"url": "https://vimeo.com/1"}) == "podcast"           # talks, meetings: speech-led
    assert content_type_for({"url": "upload://uploads/a.mp4"}) == "podcast"
    assert content_type_for({"url": "https://youtu.be/x", "ct": "gaming"}) == "gaming"   # signed ticket wins
    assert content_type_for({"url": "https://youtu.be/x", "ct": "IRL"}) == "irl"
    assert content_type_for({"url": "https://www.twitch.tv/videos/1", "ct": "bogus"}) == "gaming"


if __name__ == "__main__":
    test_accepts_any_filmed_content_host()
    test_rejects_unsafe_links()
    test_content_type()
    print("ok - customer sources")
