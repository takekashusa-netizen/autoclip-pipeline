"""Fast checks for talker framing in export_formats.py (synthetic face data, no video).

Covers the rules: a speaker change is a hard cut, the camera holds still within a shot,
it pans only when the talker really moves, two people talking over each other do not
make the angle flicker, and vertical sources get a punch-in instead of a no-op crop.
"""
import os, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import export_formats as ef  # noqa: E402

W, H = 1920, 1080          # landscape source, 9:16 crop (camera moves along x)
AR = 9 / 16


def rows_for(seconds, faces_at, mouth_at):
    """faces_at(t) -> [(cx, cy, fw)], mouth_at(t, index) -> mouth value. One row per STEP."""
    n = int(round(seconds / ef.STEP))
    out = []
    for i in range(n):
        t = i * ef.STEP
        out.append({"t": t, "faces": [(cx, cy, fw, mouth_at(t, j))
                                      for j, (cx, cy, fw) in enumerate(faces_at(t))]})
    return out


def run(rows, w=W, h=H, ar=AR, zoom=1.0):
    rows = ef.assign_tracks(rows, w)
    plan = ef.talker_plan(rows, w, h)
    cw, ch, keys = ef.camera_keys(plan, w, h, ar, zoom)
    return plan, keys, cw, ch


def hard_cuts(keys, size):
    """Pairs of keyframes almost at the same time with a large move."""
    kx = keys["x"]
    return [(kx[i][0], kx[i + 1][0]) for i in range(len(kx) - 1)
            if kx[i + 1][0] - kx[i][0] < 0.01 and abs(kx[i + 1][1] - kx[i][1]) > size / 2]


def test_speaker_change_is_a_hard_cut_to_the_new_angle():
    rows = rows_for(30, lambda t: [(400, 500, 200), (1500, 500, 200)],
                    lambda t, j: 40.0 if (j == 0) == (t < 10) else 1.0)
    plan, keys, cw, _ch = run(rows)
    tids = [p[1] for p in plan]
    switches = [i for i in range(1, len(tids)) if tids[i] != tids[i - 1]]
    assert len(switches) == 1, f"expected one speaker change, got {len(switches)}"
    assert 9.5 <= plan[switches[0]][0] <= 11.5
    cuts = hard_cuts(keys, cw)
    assert len(cuts) == 1, f"expected one hard cut, got {cuts}"
    assert abs(cuts[0][0] - plan[switches[0]][0]) < 0.3


def test_camera_holds_still_for_small_movement_inside_dead_zone():
    jitter = [(960, 500, 200), (972, 500, 200), (948, 500, 200), (965, 500, 200)]
    rows = rows_for(20, lambda t: [jitter[int(t / 0.5) % 4]], lambda t, j: 30.0)
    _plan, keys, cw, _ch = run(rows)
    assert len(keys["x"]) == 2, f"camera should not pan for small moves, got {len(keys['x'])-2} pans"


def test_camera_pans_only_when_talker_moves_past_dead_zone():
    rows = rows_for(20, lambda t: [(800 if t < 10 else 1200, 500, 200)], lambda t, j: 30.0)
    _plan, keys, _cw, _ch = run(rows)
    assert abs(keys["x"][-1][1] - 1200) < 2, f"camera should end on the moved talker, got {keys['x'][-1][1]}"
    pan_times = [k[0] for k in keys["x"] if 10.0 <= k[0] <= 11.2]
    assert pan_times, "expected a pan that starts once the talker has stayed moved"
    assert keys["x"][-1][0] - 10.0 < 11.5


def test_two_people_talking_over_each_other_do_not_flicker():
    def mouth(t, j):
        phase = int(round(t / ef.STEP)) % 2
        return 40.0 if (j == phase) else 10.0
    rows = rows_for(20, lambda t: [(400, 500, 200), (1500, 500, 200)], mouth)
    plan, _keys, _cw, _ch = run(rows)
    assert len({p[1] for p in plan}) == 1, "angle flickered between two talkers"


def test_vertical_source_gets_punch_in_and_moves_on_both_axes():
    vw, vh = 1080, 1920  # already 9:16, so the old crop was a no-op
    rows = rows_for(12, lambda t: [(540 + (60 if t > 6 else 0), 900 + (150 if t > 6 else 0), 300)],
                    lambda t, j: 30.0)
    plan, keys, cw, ch = run(rows, w=vw, h=vh, ar=AR, zoom=ef.PUNCH_IN)
    assert cw < vw and ch < vh, "punch-in must crop smaller than the source"
    assert abs(cw / ch - AR) < 0.01, "punch-in must keep 9:16"
    assert len(keys["y"]) > 2, "vertical camera must follow the talker on the y axis"


def test_plan_and_keys_are_well_formed():
    assert ef.talker_plan([], W, H) == []
    rows = rows_for(5, lambda t: [(960, 500, 200)], lambda t, j: 10.0)
    _plan, keys, cw, _ch = run(rows)
    for axis in ("x", "y"):
        times = [k[0] for k in keys[axis]]
        assert all(b > a for a, b in zip(times, times[1:])), "keyframe times must increase"
    assert cw == int(H * AR) // 2 * 2


def test_crop_filter_emits_frame_commands_within_the_source():
    rows = rows_for(8, lambda t: [(400, 500, 200), (1500, 500, 200)],
                    lambda t, j: 40.0 if (j == 0) == (t < 4) else 1.0)
    rows = ef.assign_tracks(rows, W)
    plan = ef.talker_plan(rows, W, H)
    text, cmds = ef.crop_filter(W, H, AR, plan, 30.0, cmd_name="/tmp/x.cmd")
    assert text.startswith("sendcmd=f=/tmp/x.cmd,crop@gz=")
    lines = cmds.splitlines()
    assert len(lines) > 200
    vals = [float(l.split()[-1].rstrip(";")) for l in lines if " x " in l]
    cw, _ch = ef.crop_size(W, H, AR)
    assert min(vals) >= 0 and max(vals) <= W - cw


def test_assign_tracks_keeps_identity_across_samples():
    rows = [{"t": 0.0, "faces": [(400, 500, 200, 0.0), (1500, 500, 200, 0.0)]},
            {"t": 0.25, "faces": [(1502, 500, 200, 0.0), (402, 500, 200, 0.0)]}]
    rows = ef.assign_tracks(rows, W)
    first = {f[1]: f[0] for f in rows[0]["faces"]}
    second = {f[1]: f[0] for f in rows[1]["faces"]}
    assert first[400] == second[402] and first[1500] == second[1502]
    assert first[400] != first[1500]
