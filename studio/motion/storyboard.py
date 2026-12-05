"""Story & shot generator: topic -> strict scene-by-scene JSON blueprint for the Motion Studio.

Claude acts as the animation director and returns JSON only. The JSON is the single source of
truth for every downstream step (voice, visuals, captions, render), so it is validated and
normalised here before anything else touches it.

  generate(topic, duration=30, aspect='9:16')  -> storyboard dict (calls Claude)
  load(path)                                   -> storyboard dict from a hand-written / saved JSON
  validate(sb)                                 -> (clean storyboard, [warnings])
"""
import json, os, re, sys

VISUAL_TYPES = ('title', 'bullets', 'stat', 'chart', 'quote', 'character', 'compare')
CAMERA = ('static', 'slow_zoom_in', 'slow_zoom_out', 'pan_left', 'pan_right', 'pan_up', 'push_in_fast', 'shake')
ASPECTS = {'9:16': (1080, 1920), '16:9': (1920, 1080), '1:1': (1080, 1080)}

SYSTEM_PROMPT = """You are an automated animation director for TakeKash's in-house Motion Studio.
Given a TOPIC and a target DURATION in seconds, write a complete animated video as ONE JSON object.
Output JSON only: no prose, no markdown fences.

Rules
- Pacing: scene 1 is a visual hook of at most 3 seconds with 4-8 words of narration that creates curiosity.
  Every later scene has 10-15 words of punchy narration, so the picture changes every 4-5 seconds.
- Scene count: about DURATION / 4.5 scenes. The last scene is a call to action.
- Narration is read aloud by a TTS voice and also shown as captions: plain words, no emojis, no hashtags,
  spell out symbols ("percent", "dollars"). Write brand names normally (TakeKash, takekash.com);
  the voice engine handles their pronunciation.
- Character lock: define "character_sheet" once with exact physical traits, clothing and art style.
  Whenever a scene shows the character, copy those exact descriptors into its image_prompt word for word.
- Visuals are rendered as motion graphics, so every scene needs a "visual" block the renderer can draw
  without any image model. Keep on-screen text short: headline <= 6 words, each bullet <= 5 words.
- Never name competing products or companies; say "other tools" instead. Never state revenue targets.

Schema
{
  "title": str,
  "aspect": "9:16" | "16:9" | "1:1",
  "palette": {"bg": "#hex", "fg": "#hex", "accent": "#hex"},
  "character_sheet": {"name": str, "traits": str, "clothing": str, "art_style": str},
  "scenes": [
    {
      "scene_number": int,
      "narration": str,
      "visual": {
        "type": "title" | "bullets" | "stat" | "chart" | "quote" | "character" | "compare",
        "headline": str,
        "items": [str],                         // bullets: 2-4 items; compare: exactly 2 items
        "value": str, "label": str,             // stat: e.g. "10x", "faster renders"
        "data": [{"label": str, "value": number}] // chart: 3-5 bars
      },
      "image_prompt": str,                      // detailed visual description + art style (kept for AI image tools)
      "camera_motion": "static" | "slow_zoom_in" | "slow_zoom_out" | "pan_left" | "pan_right" | "pan_up" | "push_in_fast" | "shake",
      "duration_seconds": number
    }
  ]
}"""


def _hex(c, default):
    if isinstance(c, str) and re.fullmatch(r'#?[0-9a-fA-F]{6}', c.strip()):
        c = c.strip().lstrip('#')
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return default


def validate(sb):
    """Normalise a storyboard so the renderer never has to guess. Returns (sb, warnings)."""
    warn = []
    if not isinstance(sb, dict) or not isinstance(sb.get('scenes'), list) or not sb['scenes']:
        raise ValueError('storyboard needs a non-empty "scenes" list')
    out = {
        'title': str(sb.get('title') or 'Untitled'),
        'aspect': sb.get('aspect') if sb.get('aspect') in ASPECTS else '9:16',
        'palette': {},
        'character_sheet': sb.get('character_sheet') or {},
        'scenes': [],
    }
    pal = sb.get('palette') or {}
    out['palette'] = {'bg': _hex(pal.get('bg'), (14, 17, 20)), 'fg': _hex(pal.get('fg'), (244, 245, 242)),
                      'accent': _hex(pal.get('accent'), (232, 69, 47))}
    for i, s in enumerate(sb['scenes'], 1):
        if not isinstance(s, dict):
            warn.append(f'scene {i}: not an object, dropped'); continue
        narr = re.sub(r'\s+', ' ', str(s.get('narration') or '')).strip()
        if not narr:
            warn.append(f'scene {i}: empty narration, dropped'); continue
        words = len(narr.split())
        if i == 1 and words > 10:
            warn.append(f'scene 1: hook has {words} words (aim for 4-8)')
        elif i > 1 and not 6 <= words <= 20:
            warn.append(f'scene {i}: {words} narration words (aim for 10-15)')
        v = s.get('visual') if isinstance(s.get('visual'), dict) else {}
        vt = v.get('type') if v.get('type') in VISUAL_TYPES else ('title' if i == 1 else 'bullets')
        if v.get('type') not in VISUAL_TYPES:
            warn.append(f'scene {i}: visual type {v.get("type")!r} unknown, using {vt}')
        items = [str(x) for x in (v.get('items') or []) if str(x).strip()][:4]
        data = []
        for d in (v.get('data') or [])[:6]:
            try: data.append({'label': str(d['label']), 'value': float(d['value'])})
            except (KeyError, TypeError, ValueError): pass
        if vt == 'bullets' and not items: vt = 'title'
        if vt == 'compare' and len(items) < 2: vt = 'bullets' if items else 'title'
        if vt == 'chart' and len(data) < 2: vt = 'title'; warn.append(f'scene {i}: chart without data, using title')
        cam = s.get('camera_motion') if s.get('camera_motion') in CAMERA else 'slow_zoom_in'
        try: dur = float(s.get('duration_seconds') or 0)
        except (TypeError, ValueError): dur = 0
        dur = min(max(dur or (3.0 if i == 1 else 4.5), 1.5), 12.0)
        out['scenes'].append({
            'scene_number': len(out['scenes']) + 1,
            'narration': narr,
            'visual': {'type': vt, 'headline': str(v.get('headline') or '').strip(), 'items': items,
                       'value': str(v.get('value') or '').strip(), 'label': str(v.get('label') or '').strip(), 'data': data},
            'image_prompt': str(s.get('image_prompt') or ''),
            'camera_motion': cam,
            'duration_seconds': dur,
        })
    if not out['scenes']:
        raise ValueError('no usable scenes')
    return out, warn


def parse_json(text):
    """Claude is told to return bare JSON; still tolerate fences or a stray sentence around it."""
    t = text.strip()
    t = re.sub(r'^```(?:json)?\s*|\s*```$', '', t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find('{'), t.rfind('}')
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])
        raise


def _model():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'lib'))
    try:
        from ai_router import model_for_task
        return model_for_task('storyboard')
    except Exception:
        return os.environ.get('AI_MODEL_STORYBOARD', 'claude-sonnet-5-5')


def generate(topic, duration=30, aspect='9:16', brand_notes='', client=None):
    """Ask Claude for the storyboard. `client` is injectable for tests."""
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    user = f'TOPIC: {topic}\nDURATION: {int(duration)} seconds\nASPECT: {aspect}'
    if brand_notes:
        user += f'\nBRAND NOTES: {brand_notes}'
    msg = client.messages.create(model=_model(), max_tokens=4000, system=SYSTEM_PROMPT,
                                 messages=[{'role': 'user', 'content': user}])
    text = ''.join(getattr(b, 'text', '') for b in msg.content)
    sb = parse_json(text)
    sb.setdefault('aspect', aspect)
    return sb


def load(path):
    with open(path) as f:
        return json.load(f)


def to_markdown(sb):
    """Human-readable shot list (for review before rendering)."""
    lines = [f"# {sb['title']}", '', f"Aspect {sb['aspect']}"]
    cs = sb.get('character_sheet') or {}
    if cs:
        lines += ['', '**Character:** ' + '; '.join(f'{k}: {v}' for k, v in cs.items())]
    for s in sb['scenes']:
        v = s['visual']
        lines += ['', f"## Scene {s['scene_number']} · {s['duration_seconds']:.1f}s · {v['type']} · {s['camera_motion']}",
                  f"> {s['narration']}"]
        if v['headline']: lines.append(f"- Headline: {v['headline']}")
        for it in v['items']: lines.append(f'- {it}')
        if v['value']: lines.append(f"- Stat: {v['value']} {v['label']}")
        for d in v['data']: lines.append(f"- {d['label']}: {d['value']:g}")
    return '\n'.join(lines) + '\n'
