import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
import generate_clip_metadata as G

T = "bro he was one plate and still took all three of them down on the roof, chat went crazy"

def test_real_flat_posts_are_flagged():
    for t in ["INSANE 🔥 5 hits, real audio-detected highlight. Follow for more.",
              "MELTED THEM 🔥 4 hits", "CLEAN 🔥 7 hits", "Highlight clip #3"]:
        assert G.generic_title_flags(t, T), t

def test_specific_hooks_pass():
    for t in ["One plate left and he still took all three on the roof",
              "Down to one plate, he wiped the whole squad",
              "Ted Kennedy exposed the CIA's secret mercenary payments"]:
        assert G.generic_title_flags(t, T) == [], t

def test_score_penalizes_generic_title():
    meta = {"description": "", "hashtags": ["#ApexLegends"]}
    bad = G.score_clip_metadata({**meta, "title": "INSANE 🔥 5 hits, real audio-detected highlight"}, T, "apex legends")
    good = G.score_clip_metadata({**meta, "title": "One plate left and he still took all three on the roof"}, T, "apex legends")
    assert bad["specificity_flags"] and not good["specificity_flags"]
    assert good["hook_ctr"] > bad["hook_ctr"]
