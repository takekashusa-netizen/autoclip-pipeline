#!/usr/bin/env python3
"""make_reel.py FOLDER OUT.mp4 [--require-bleeped]
Joins every clip in FOLDER (sorted by name) into one reel. Uses NAME.bleeped.mp4 when it exists,
else the original. --require-bleeped stops if any clip has no bleep pass yet (no .bleeped.json)."""
import sys, os, glob, subprocess, tempfile
a=[x for x in sys.argv[1:] if not x.startswith('--')]
req='--require-bleeped' in sys.argv
if len(a)<2: sys.exit(__doc__)
folder,out=a[0],a[1]
orig=sorted(p for p in glob.glob(os.path.join(folder,'*.mp4')) if not p.endswith('.bleeped.mp4'))
use=[];missing=[]
for p in orig:
    b=p[:-4]+'.bleeped.mp4'
    if os.path.exists(b): use.append(b)
    elif os.path.exists(p[:-4]+'.bleeped.json'): use.append(p)   # checked, nothing to bleep
    else: missing.append(p); use.append(p)
if req and missing:
    sys.exit('not bleeped yet: %d clips (first: %s)'%(len(missing),os.path.basename(missing[0])))
out=os.path.abspath(out); tmp=out+'.parts'; os.makedirs(tmp,exist_ok=True); lst=[]
for i,p in enumerate(use):
    t=os.path.join(tmp,'%03d.mp4'%i)
    if not os.path.exists(t):
      subprocess.run(['ffmpeg','-y','-v','error','-i',p,'-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-r','30','-c:a','aac','-ar','48000','-ac','2','-b:a','160k',t+'.tmp.mp4'],check=True); os.replace(t+'.tmp.mp4',t)
    lst.append(t)
lf=os.path.join(tmp,'l.txt'); open(lf,'w').write(''.join("file '%s'\n"%x for x in lst))
subprocess.run(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',lf,'-c','copy','-movflags','+faststart',out],check=True)
import shutil; shutil.rmtree(tmp,ignore_errors=True)
print('reel:',out,len(use),'clips',('(%d not bleeped)'%len(missing)) if missing else '')
