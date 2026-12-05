"""Storyboard -> video checks (no Claude call, no model downloads)."""
import json, os, shutil, subprocess, sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'studio', 'motion'))
EXAMPLE = os.path.join(ROOT, 'presets', 'story_example.json')


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv('MOTION_HOME', str(tmp_path / 'w'))


def test_validate_normalises_bad_input():
    import storyboard as SB
    sb, warn = SB.validate({'aspect': '4:3', 'palette': {'bg': 'nope', 'accent': '#00ff00'}, 'scenes': [
        {'narration': 'A very long hook that keeps going well past the ten word limit for hooks', 'visual': {'type': 'hologram'}},
        {'narration': '', 'visual': {'type': 'title'}},
        {'narration': 'Chart with no data at all should fall back to a plain title card ok', 'visual': {'type': 'chart'},
         'camera_motion': 'barrel_roll', 'duration_seconds': 99},
        {'narration': 'Compare needs two sides but this one only has one side listed here', 'visual': {'type': 'compare', 'items': ['x']}},
    ]})
    assert sb['aspect'] == '9:16' and sb['palette']['accent'] == (0, 255, 0) and sb['palette']['bg'] == (14, 17, 20)
    assert [s['scene_number'] for s in sb['scenes']] == [1, 2, 3]          # empty narration dropped, renumbered
    assert sb['scenes'][0]['visual']['type'] == 'title'
    assert sb['scenes'][1]['visual']['type'] == 'title' and sb['scenes'][1]['camera_motion'] == 'slow_zoom_in'
    assert sb['scenes'][1]['duration_seconds'] == 12.0
    assert sb['scenes'][2]['visual']['type'] == 'bullets'
    assert any('hook' in w for w in warn)
    with pytest.raises(ValueError):
        SB.validate({'scenes': []})


def test_parse_json_tolerates_fences():
    import storyboard as SB
    assert SB.parse_json('```json\n{"a": 1}\n```') == {'a': 1}
    assert SB.parse_json('Here you go: {"a": 2} hope it helps') == {'a': 2}


def test_generate_uses_director_prompt():
    import storyboard as SB
    seen = {}

    class Msgs:
        def create(self, **kw):
            seen.update(kw)
            class B: text = open(EXAMPLE).read()
            class M: content = [B()]
            return M()

    class Client: messages = Msgs()
    sb = SB.generate('one tool instead of six', 30, '16:9', client=Client())
    assert seen['system'] == SB.SYSTEM_PROMPT and 'DURATION: 30' in seen['messages'][0]['content']
    assert SB.validate(sb)[0]['scenes']


def test_timing_follows_voice_and_words_fill_clip():
    import storyboard as SB, storyrender as SR
    sb, _ = SB.validate(SB.load(EXAMPLE))
    meta = {f"s{i:02d}": {'dur': 2.0 + i} for i in range(1, len(sb['scenes']) + 1)}
    timing, total = SR.plan(sb, meta)
    assert timing[0]['len'] == pytest.approx(SR.LEAD + 3.0 + SR.BREATH)
    assert total == pytest.approx(sum(t['len'] for t in timing))
    w = SR.word_times('one two three', 1.0, 3.0)
    assert w[0][1] == 1.0 and w[-1][2] == pytest.approx(4.0)


@pytest.mark.parametrize('aspect', ['9:16', '16:9', '1:1'])
def test_every_visual_type_draws(aspect):
    import storyboard as SB, storyrender as SR
    raw = SB.load(EXAMPLE); raw['aspect'] = aspect
    raw['scenes'].append({'narration': 'Quote scene for coverage of the quote renderer here', 'visual': {'type': 'quote', 'headline': 'Ship it', 'label': 'Kash'},
                          'camera_motion': 'shake'})
    sb, _ = SB.validate(raw)
    timing, total = SR.plan(sb)
    R = SR.Renderer(sb, timing, total)
    for tm in timing:
        for f in (0.05, 0.5, 0.95):
            im = R.frame(tm['start'] + tm['len'] * f)
            assert im.size == SB.ASPECTS[aspect]


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='ffmpeg missing')
def test_silent_render_end_to_end(tmp_path):
    pytest.importorskip('soundfile')
    import storyboard as SB, storyrender as SR
    sb = {'aspect': '1:1', 'scenes': [{'narration': 'Short hook', 'visual': {'type': 'title', 'headline': 'Hi'}, 'duration_seconds': 1.5},
                                      {'narration': 'Stat scene', 'visual': {'type': 'stat', 'value': '3x', 'label': 'faster'}, 'duration_seconds': 1.5}]}
    out = tmp_path / 'v.mp4'
    res = SR.render(sb, str(out), str(tmp_path / 'work'), use_voice=False, log=lambda *a: None)
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(out)],
                           capture_output=True, text=True).stdout
    assert abs(float(probe) - 3.0) < 0.2 and res['duration'] == 3.0
    assert json.load(open(tmp_path / 'work' / 'storyboard.json'))['scenes'][1]['visual']['type'] == 'stat'
