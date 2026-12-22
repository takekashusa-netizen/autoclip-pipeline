#!/usr/bin/env python3
"""make_vertical.py FOLDER OUTDIR [--budget 150]  -- 1080x1920 versions of every clip (bleeped copy when it exists): blurred fill, gameplay centered, gold label bar. Resumable."""
import sys, os, glob, subprocess, time
a=[x for x in sys.argv[1:] if not x.startswith('--')]; budget=150
if '--budget' in sys.argv: budget=int(sys.argv[sys.argv.index('--budget')+1])
folder,outd=a[0],a[1]; os.makedirs(outd,exist_ok=True); t0=time.time()
FONT=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','assets','fonts','Lato-Black.ttf')
fc=("[0:v]split[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:5,eq=brightness=-0.12[bg];"
    "[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2[v];"
    "[v]drawbox=x=0:y=210:w=1080:h=110:color=0xFFC828@1:t=fill,"
    "drawtext=fontfile=%s:text='RAQUAN  |  NBA 2K27':fontcolor=black:fontsize=62:x=(w-text_w)/2:y=238[o]"%FONT)
clips=sorted(p for p in glob.glob(os.path.join(folder,'*.mp4')) if not p.endswith('.bleeped.mp4'))
done=0
for p in clips:
    out=os.path.join(outd,os.path.basename(p)[:-4]+'_9x16.mp4')
    if os.path.exists(out): done+=1; continue
    if time.time()-t0>budget: continue
    src=p[:-4]+'.bleeped.mp4'
    if not os.path.exists(src): src=p
    subprocess.run(['ffmpeg','-y','-v','error','-i',src,'-filter_complex',fc,'-map','[o]','-map','0:a','-c:v','libx264','-preset','veryfast','-crf','21','-pix_fmt','yuv420p','-r','30','-c:a','aac','-b:a','160k','-movflags','+faststart',out+'.part.mp4'],check=True)
    os.replace(out+'.part.mp4',out); done+=1
print('vertical done: %d/%d'%(done,len(clips)))
