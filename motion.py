#!/usr/bin/env python3
"""TakeKash Motion Studio — character videos made in-house, no outside services at render time.

  python3 motion.py assets  SHEET.png  [--preset presets/kash.json]   # cut + 4x-upscale character assets
  python3 motion.py poster  ART.png    [--preset presets/kash.json]   # hero art 2x + background stage
  python3 motion.py voice   [--preset presets/kash.json]              # King narration (Kokoro, local)
  python3 motion.py score                                             # taiko/koto soundtrack mixed with the voice
  python3 motion.py preview                                           # 10 frames -> motion_work/out/preview.jpg
  python3 motion.py render  [--name kash_tour]                        # full 9:16 video with sound
  python3 motion.py make    SHEET.png ART.png [--preset ...]          # everything, in order
  python3 motion.py story   --topic "..." [--duration 30] [--aspect 9:16]  # Claude storyboard JSON -> voiced, animated MP4
  python3 motion.py story   --script board.json [--silent] [--plan]   # render a saved/hand-written storyboard (--plan: JSON+shot list+contact sheet only)

Models download once from GitHub (Kokoro voice: Apache-2.0, Real-ESRGAN anime: BSD-3) into motion_work/models.
Work files (art, voice, renders) stay in motion_work/ and are git-ignored.
"""
import argparse, json, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
MOT = os.path.join(HERE, 'studio', 'motion')
sys.path.insert(0, MOT)
import config  # noqa: E402

def sh(*a): subprocess.run([sys.executable, *a], cwd=MOT, check=True)

def main():
    p = argparse.ArgumentParser(description='TakeKash Motion Studio')
    p.add_argument('cmd', choices=['assets', 'poster', 'voice', 'score', 'preview', 'render', 'seo', 'make', 'story'])
    p.add_argument('files', nargs='*')
    p.add_argument('--preset', default=os.path.join(HERE, 'presets', 'kash.json'))
    p.add_argument('--name', default='kash_tour')
    p.add_argument('--topic', help='story: what the video is about')
    p.add_argument('--duration', type=float, default=30, help='story: target seconds')
    p.add_argument('--aspect', default='9:16', choices=['9:16', '16:9', '1:1'])
    p.add_argument('--script', help='story: storyboard JSON to render instead of asking Claude')
    p.add_argument('--brand', default='', help='story: extra brand notes for the director prompt')
    p.add_argument('--music', help='story: optional music bed (wav/flac), mixed low under the voice')
    p.add_argument('--silent', action='store_true', help='story: no voice; use each scene duration_seconds')
    p.add_argument('--plan', action='store_true', help='story: stop after storyboard + shot list + contact sheet')
    a = p.parse_args()
    if a.cmd == 'story':
        return story(a)
    P = json.load(open(a.preset))
    if a.cmd in ('assets', 'make'):
        import extract
        print(json.dumps(extract.run(a.files[0], config.ASSETS, a.preset)))
    if a.cmd in ('poster', 'make'):
        import prep
        prep.run(a.files[-1] if a.cmd == 'poster' else a.files[1], a.preset); print('poster + stage ready')
    if a.cmd in ('voice', 'make'):
        import voice
        print(json.dumps(voice.make(P['lines']), indent=1))
    if a.cmd in ('score', 'make'):
        sh('score.py')
    if a.cmd == 'preview':
        sh('render.py', 'preview')
        print(os.path.join(config.OUT, 'preview.jpg'))
    if a.cmd in ('render', 'make'):
        import tour
        mid = round(tour.DUR / 2, 2)
        procs = [subprocess.Popen([sys.executable, 'render.py', 'render', '0', str(mid), 'p1'], cwd=MOT),
                 subprocess.Popen([sys.executable, 'render.py', 'render', str(mid), str(tour.DUR + 0.1), 'p2'], cwd=MOT)]
        if any(pr.wait() for pr in procs): sys.exit('render failed')
        o = config.OUT
        open(f'{o}/list.txt', 'w').write(f"file '{o}/p1.mp4'\nfile '{o}/p2.mp4'\n")
        final = f'{o}/{a.name}.mp4'
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'concat', '-safe', '0', '-i', f'{o}/list.txt', '-i', f'{o}/tour.wav',
                        '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-shortest', '-movflags', '+faststart',
                        final + '.tmp.mp4'], check=True)
        os.replace(final + '.tmp.mp4', final); print(final)
    if a.cmd in ('seo', 'make'):
        sys.path.insert(0, os.path.join(HERE, 'lib'))
        import seo_popular as SP
        S = P.get('seo', {})
        pack = SP.shorts_pack(S.get('subject', 'TakeKash'), S.get('hook', 'TakeKash'), S.get('lines', []),
                              links=S.get('links', []), brand_line=S.get('brand_line', ''), live=True, pinned=S.get('topics'))
        os.makedirs(config.OUT, exist_ok=True)
        base = os.path.join(config.OUT, a.name + '_seo')
        json.dump(pack, open(base + '.json', 'w'), indent=1, ensure_ascii=False)
        md = []
        for plat in ('shorts', 'tiktok', 'instagram'):
            d = pack[plat]; md.append(f"## {plat.upper()}")
            if d.get('title'): md.append(f"**Title:** {d['title']}")
            md.append("**Description:**\n" + d['description'])
            if d.get('tags'): md.append("**Tags:** " + ', '.join(d['tags']))
        open(base + '.md', 'w').write('\n\n'.join(md)); print(base + '.md')

def story(a):
    import storyboard as SB, storyrender as SR
    if a.script:
        sb = SB.load(a.script)
    elif a.topic:
        sb = SB.generate(a.topic, a.duration, a.aspect, a.brand)
    else:
        sys.exit('story needs --topic or --script')
    if a.aspect and not a.script: sb['aspect'] = a.aspect
    sb, warn = SB.validate(sb)
    for w in warn: print('note:', w)
    work = os.path.join(config.OUT, a.name)
    os.makedirs(work, exist_ok=True)
    json.dump(sb, open(os.path.join(work, 'storyboard.json'), 'w'), indent=1, ensure_ascii=False)
    open(os.path.join(work, 'storyboard.md'), 'w').write(SB.to_markdown(sb))
    print(SR.contact_sheet(sb, os.path.join(work, 'contact.jpg')))
    if a.plan:
        print(os.path.join(work, 'storyboard.md')); return
    res = SR.render(sb, os.path.join(config.OUT, a.name + '.mp4'), work, use_voice=not a.silent, music=a.music)
    print(json.dumps(res, indent=1))


if __name__ == '__main__':
    main()
