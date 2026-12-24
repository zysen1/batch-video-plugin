"""Two silent vertical edits from the approved image list + an optional real Blender turntable."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

FPS = 24
BASE = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Text,Arial,28,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

def clean(s, limit=42):
    return ' '.join(re.sub(r'[{}\\\x00-\x1f]', ' ', s).split())[:limit]

def clock(t):
    return '0:%02d:%05.2f' % (int(t // 60), t % 60)

def color(hexcode):
    return r'\1c&H' + hexcode[4:] + hexcode[2:4] + hexcode[:2] + '&'

def line(t, end, tags, text, layer=1):
    return 'Dialogue: %d,%s,%s,Text,,0,0,0,,{%s}%s\n' % (layer,clock(t),clock(end),tags,text)

def rect(w, h):
    return f'm 0 0 l {w} 0 {w} {h} 0 {h}'

def label(t, end, text, x, y, size, ink, motion=0, hero=False, stretch=100):
    # Keep all copy inside the left 85% and above the platform action bar.
    face = 'Impact' if hero else 'Arial'
    if re.search('[\u3000-\u9fff]',text): face = 'Hiragino Sans'
    placement = (rf'\move({x-motion},{y},{x},{y},0,220)' if motion else rf'\pos({x},{y})')
    return line(t, end, placement+rf'\fn{face}\fs{size}\b{0 if hero else 1}\fscx{stretch}'+color(ink),clean(text))

def plan(product, model, yt, angle):
    pics = product['images']
    main = pics[0]
    worn = [i for i in pics if i['role']=='model']
    close = [i for i in pics if i['role']=='detail']
    wide = [i for i in pics if i['role']=='scene']
    # Keep the exact shot provenance even if some views are missing.
    kind = product['category']
    coat = kind=='garment'
    special = model and kind=='headphones' and 'fairbuds xl' in product['name'].lower()
    fleece = model and coat and 'fleece' in product['name'].lower()
    style = 'FIT CHECK' if coat else ('ON REPEAT' if kind=='headphones' else 'FIRST LOOK')
    lead = angle or ('ONE LAYER' if fleece else 'IN ROTATION' if special else style)
    cover = worn[0] if worn else main
    second = close[0] if close else (worn[1] if len(worn)>1 else pics[-1])
    alt = worn[-1] if worn else (wide or pics)[-1]
    final = 'ZIP IT UP?' if fleece else 'GO GREEN?' if special and 'green' in product['color'].lower() else 'YOUR PICK?'
    middle = 'FOLD IT.' if special and close else 'THE BACK' if fleece and second['role']=='model' else 'LOOK CLOSER'
    detail = 'HIGH COLLAR' if fleece else 'THE HINGE' if special and close else 'UP CLOSE'
    def photo(item, frames, title, tag='', zoom=1):
        return (item,frames,title,tag or {'model':'ON BODY','scene':'IN USE','detail':'DETAIL'}.get(item['role'],'PRODUCT'),zoom)
    spin = (None,48,'ALL ANGLES','3D STUDY',1) if model else photo(pics[-1],48,'ANOTHER LOOK')
    if yt:
        return [photo(cover,54,lead),photo(main,36,detail,'DETAIL',1.32 if fleece else 1.16),
                photo(second,36,middle),spin,photo(alt,48,style),photo(main,48,final)]
    return [photo(alt if not coat else cover,36,style),photo(second,24,middle),photo(main,24,lead),
            spin,photo(cover if not coat else alt,36,'IN THE WILD' if special else 'HEAD TO TOE' if fleece else 'ONE MORE'),
            photo(main,48,final)]
    
def graphic(t, end, shot, index, total, p, yt):
    item, length, headline, tag, _ = shot
    dark, paper, accent = ('162526','F3F4EF','FF602F') if p['category']=='garment' else ('092E26','F3F6ED','CBFF43')
    spin = not item
    bg = (dark if spin else accent if index==1 else paper)
    ink = paper if spin else dark
    hi = accent if spin else dark
    lower, upper = '', ''
    if spin:
        # Perspective-style orbital lines sit behind the rotating mesh.
        for i in range(6):
            dur=round((end-t)*1000)
            z=4+6*i
            curve='m 0 80 b 0 -26 640 -26 640 80 640 186 0 186 0 80'
            lower+=line(t,end,rf'\an5\pos(360,628)\frz{z}\t(0,{dur},\frz{z-40})\p1\bord2\1a&HFF&\3a&H62&'+color(accent).replace(r'\1c',r'\3c'),curve)
    number=f'{index+1:02}  /  {total:02}'
    upper+=label(t,end,tag,44,94,26,hi,18)
    upper+=label(t,end,number,511,94,24,ink)
    title = clean(headline,19).upper()
    width = sum(.32 if c in ' I.!' else .79 if c in 'MW' else .58 for c in title)
    sz = min(123,int(575/max(1,width)))
    upper+=label(t,end,title,40,228-sz,sz,hi,62,True)
    sub = clean(p['name'].replace("Men's ","").replace('Fleece Jacket','Fleece'),36)
    upper+=label(t,end,sub,44,978,min(36, int(850/max(1,len(sub)))),ink,22)
    info = clean(p.get('color','') or '',24).upper()
    cta = ('Would you wear it?' if p['category']=='garment' else 'Would you pick this one?')
    subtitle=cta if index==total-1 else (info or 'FIELD NOTES')
    upper+=label(t,end,subtitle,44,1024,27,ink,14)
    upper+=line(t,end,rf'\pos(44,1076)\p1'+color(ink)+r'\1a&HC8&',rect(578,4))
    start,stop=round(578*index/total),round(578*(index+1)/total)
    upper+=line(t,end,rf'\pos(44,1075)\p1\fscx{start*100//578}\t(0,{int(1000*(end-t))},\fscx{stop*100//578})'+color(hi if spin or index==1 else accent),rect(578,6))
    if index:
        # A short diagonal shutter crosses only the cut.
        upper+=line(t-.13,t+.14,rf'\move(-500,-200,920,-200)\frz-10\p1'+color(accent if index!=1 else dark),rect(300 if yt else 440,1900),4)
    return bg, lower, upper

def ff(ffmpeg, args, wd):
    proc=subprocess.run([ffmpeg,'-hide_banner','-v','error','-nostdin','-y',*args],cwd=wd,
                        stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=240)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode('utf8','replace')[-800:])

def compose(ffmpeg, folder, p, yt, model, trends):
    folder=Path(folder).resolve()
    output='YouTube-Shorts' if yt else 'TikTok'
    angle=next((row['angle'] for row in trends.get('items',[]) if re.fullmatch(r"[a-zA-Z .!?-]{3,18}",row.get('angle',''))),'')
    shots=plan(p,model,yt,angle)
    special_phones = model and p['category']=='headphones' and 'fairbuds xl' in p['name'].lower()
    total=sum(i[1] for i in shots)
    frames=0
    inputs, filters, timeline=[], [], []
    front,behind=BASE,BASE
    with tempfile.TemporaryDirectory(dir=folder) as wd:
        for i,shot in enumerate(shots):
            item,n,title,tag,zoom=shot
            start,stop=frames/FPS,(frames+n)/FPS
            bg,lower,upper=graphic(start,stop,shot,i,len(shots),p,yt)
            front+=upper
            behind+=lower
            duration=str(n/FPS)
            if item:
                source=item['file']
                inputs+=['-threads','2','-i',str(folder/source)]
                # Original stills remain photographs. Use generous portrait framing and intentional detail cuts.
                w=int((940 if item['role']=='model' and item['width']==item['height'] else 700)*zoom)
                h=min(w,736 if zoom==1 else w)
                if zoom>1.2:
                    sizing="scale=1480:1480:force_original_aspect_ratio=increase:flags=lanczos,crop=720:724:(iw-720)/2:28"
                elif zoom>1 and special_phones:
                    sizing="scale=1536:1536:force_original_aspect_ratio=increase:flags=lanczos,crop=720:724:(iw-720)*0.74:(ih-724)*0.54"
                elif item['role'] in ('model','scene') and item['width']/item['height']>1.34:
                    sizing="scale=760:724:force_original_aspect_ratio=increase:flags=lanczos,crop=720:724"
                elif item['role']=='model' and item['width']==item['height'] and p['category']=='garment':
                    sizing="scale=764:764:flags=lanczos,crop=720:732:22:0"
                else:
                    sizing=f'scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos'
                filters.append(f'[{i}:v]{sizing},format=rgba,setsar=1[im{i}]')
            else:
                source='model/frames/%04d.png'
                inputs+=['-threads','2','-framerate','12','-start_number','1','-i',str(folder/source)]
                filters.append(f'[{i}:v]scale=736:736:flags=lanczos,format=rgba,setsar=1,fps=24[im{i}]')
            base=f'color=c=0x{bg}:s=720x1280:r=24:d={duration},format=rgba'
            if not item: base+=f',setpts=PTS+{start}/TB,ass=under.ass,setpts=PTS-STARTPTS'
            filters.append(base+f'[base{i}]')
            yy='(H-h)/2-40'
            filters.append(f"[base{i}][im{i}]overlay=x='(W-w)/2':y='{yy}':format=auto,format=yuv420p,trim=end_frame={n},setpts=PTS-STARTPTS[o{i}]")
            timeline.append(dict(start=start,end=stop,source=source,headline=title,shot=tag))
            frames+=n
        (Path(wd)/'under.ass').write_text(behind,encoding='utf-8')
        (Path(wd)/'over.ass').write_text(front,encoding='utf-8')
        filters.append(''.join(f'[o{i}]' for i in range(len(shots)))+f'concat=n={len(shots)}:v=1:a=0,ass=over.ass,format=yuv420p[video]')
        path=Path(wd)/'film.mp4'
        ff(ffmpeg,['-filter_complex_threads','3',*inputs,'-filter_complex',';'.join(filters),'-map','[video]','-an',
                   '-frames:v',str(total),'-c:v','libx264','-threads','3','-crf','17','-preset','veryfast','-movflags','+faststart',str(path)],wd)
        ff(ffmpeg,['-xerror','-threads','2','-i',str(path),'-f','null','-'],wd)
        points='+'.join('eq(n\\,%d)'%int((q['start']+q['end'])*12) for q in timeline)
        ff(ffmpeg,['-i',str(path),'-vf',f'select={points},scale=216:384,tile=3x2','-frames:v','1','-q:v','2',str(folder/(output+'-check.jpg'))],wd)
        (folder/(output+'-shots.json')).write_text(json.dumps(timeline,indent=2,ensure_ascii=False),encoding='utf-8')
        path.replace(folder/(output+'.mp4'))
    return output+'.mp4'

