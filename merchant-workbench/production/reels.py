"""Silent social edits from supplied photos and an optional rendered 3D turntable."""
import json
import math
import re
import subprocess
import tempfile
from pathlib import Path

if __package__:
    from .channels import visual_story
else:
    from channels import visual_story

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

# These labels require evidence in the specific photo caption. Product names
# are never used as evidence of a pocket, a fastening, or a performance claim.
FEATURES = {
    'backpack': [
        (r'boarding pass', 'Boarding pass', 'Which pocket do you reach for first?'),
        (r'water bottle|bottle pocket','Bottle storage','What do you keep within reach?'),
        (r'sunglasses','Sunglasses','Where do you stash your shades?'),
        (r'suitcase|rolling luggage','On a suitcase','Take a look at the back panel.'),
        (r'laptop and (?:a )?tablet|laptop, tablet|laptop sleeve','Laptop storage','Check your device dimensions.'),
        (r'front pocket','Front pocket','Keep the small things in sight.'),
        (r'shoulder straps','The straps','See how it sits on your back.'),
        (r'mesh pocket|inside|open bag|interior|compartment','Inside the bag','What would you pack first?'),
    ],
    'garment': [
        (r'zipper|zip pull','The zipper','Take a closer look at the finish.'),
        (r'collar|neckline','The neckline','How would you layer it?'),
        (r'cuff|sleeve','The sleeves','Check the cut before choosing a size.'),
        (r'pocket','Pocket detail','Where do the small things go?'),
    ],
    'headphones': [
        (r'ear ?pads?|ear cushions?','Ear cushions','What would you check for comfort?'),
        (r'folded','Folded view','How would you pack them?'),
        (r'hinge','The hinge','Take a look at the connection.'),
        (r'headband','The headband','Take a closer look at the shape.'),
        (r'buttons?|controls?','The controls','Which control do you use the most?'),
    ],
    'common': [
        (r'hitch arm|rear axle|coupling','The bike connection','Check compatibility with your axle.'),
        (r'mesh panels?|mesh windows?','Mesh detail','Take a look at the side panel.'),
        (r'folded|folding|collapsed','The fold','Compare it with your storage space.'),
        (r'tow arm|drawbar','The tow arm','Check the full length before storing.'),
        (r'wheel|wheels','Wheel detail','Where would you roll it first?'),
        (r'back view|rear view|from behind|back panel','From the back','See the other side.'),
        (r'side view|side profile','Side profile','See the shape from another angle.'),
        (r'stitching|seam detail','The stitching','Zoom in on the finish.'),
        (r'texture|weave|fabric detail','The texture','Look at the surface up close.'),
    ],
}


def clean(s, limit=42):
    if not isinstance(s,str):
        return ''
    return ' '.join(re.sub(r'[{}\\\x00-\x1f\u202a-\u202e\u2066-\u2069]', ' ', s).split())[:limit].strip()


def feature(item,kind):
    alt=clean(item.get('alt'),350)
    for pattern, title, question in FEATURES.get(kind,[])+FEATURES['common']:
        if re.search(r'\b(?:'+pattern+r')\b',alt,re.I):
            return title,question
    return '',''


def capacity(product):
    if product.get('category')!='backpack':
        return ''
    match=re.search(r'\b(\d{1,3}(?:[.,]\d+)?)\s*(?:L|liter[s]?|litre[s]?)\b',clean(product.get('name'),180),re.I)
    return match[1]+'L' if match else ''


def wide_subject(item):
    return bool(re.search(r'\b(?:tow arm|hitch arm|drawbar|extended handle|handlebar|wheels?|paddle|ski poles?|bike trailer|bicycle)\b',
                          clean(item.get('alt'),360),re.I))


def lifestyle(item):
    return bool(re.search(r'\b(?:kneeling|crouching|cyclist|step out|riding|sitting|on sandy ground|forest clearing|walking|carrying|person|people)\b',
                          clean(item.get('alt'),360),re.I))


def clock(t):
    return '0:%02d:%05.2f' % (int(t//60),t%60)


def color(hexcode):
    return r'\1c&H'+hexcode[4:]+hexcode[2:4]+hexcode[:2]+'&'


def line(t,end,tags,text,layer=1):
    return 'Dialogue: %d,%s,%s,Text,,0,0,0,,{%s}%s\n' % (layer,clock(max(0,t)),clock(end),tags,text)


def rect(w,h):
    return f'm 0 0 l {w} 0 {w} {h} 0 {h}'


def units(text):
    return sum(.34 if c in ' iIl!:.,|' else 1.05 if ord(c)>0x2fff or c in 'MW@%' else
               .77 if c.isupper() else .62 for c in text)


def label(t,end,text,x,y,size,ink,motion=0,hero=False,stretch=100):
    """Vertical reveal, never starting beyond a horizontal screen edge."""
    text=clean(text,88)
    if not text:
        return ''
    font='Impact' if hero else 'Helvetica Neue'
    if re.search('[\u3000-\u9fff]',text):
        font='Hiragino Sans'
    x=max(44,min(int(x),530))
    width=units(text)*(.81 if hero and font=='Impact' else 1)
    size=min(size,max(12,int((626-x)/max(1,width))))
    stretch=min(stretch,int(100*(626-x)/max(1,width*size)))
    motion=min(motion,18)
    position=rf'\move({x},{y+motion},{x},{y},0,200)' if motion else rf'\pos({x},{y})'
    return line(t,end,position+rf'\fn{font}\fs{size}\b{0 if hero else 1}\fscx{stretch}'+color(ink),text,3)


def plan(product,model,yt,angle):
    """Distinct cuts for a quick social hook and a longer buying guide."""
    pics=[]
    seen=set()
    for item in product.get('images',[]):
        ref=item.get('sha256') or item.get('file')
        if ref and ref not in seen:
            pics.append(item)
            seen.add(ref)
    if not pics:
        raise RuntimeError('请先提供至少一张可用的商品图。')
    kind=product.get('category','other')
    story=visual_story(pics) if kind=='other' else kind
    products=[i for i in pics if i.get('role')=='product' and not lifestyle(i)]
    main=(products or pics)[0]
    worn=[i for i in pics if i.get('role')=='model']
    scenes=[i for i in pics if i.get('role')=='scene']
    close=[i for i in pics if i.get('role')=='detail']
    if kind=='other':
        scenes+= [i for i in pics if lifestyle(i) and i not in scenes+worn]
        close=[i for i in pics if i not in scenes+worn+[main] and
               (i.get('role')=='detail' or (feature(i,kind)[0] and i.get('role')=='product'))]
    # Prefer visually different details, not two near-identical views of one feature.
    close.sort(key=lambda i:(not bool(feature(i,kind)[0]),-min(i.get('width',0),i.get('height',0))))
    if story=='pet_trailer':
        close.sort(key=lambda i: not re.search(r'\b(?:rear axle|coupling|hand attaching)\b',i.get('alt',''),re.I))
        scenes.sort(key=lambda i: not re.search(r'\bdog sitting\b',i.get('alt',''),re.I))
    unique={}
    for i in close:
        unique.setdefault(feature(i,kind)[0] or i['file'],i)
    close=list(unique.values())
    if story=='pet_trailer':
        prefer='The bike connection' if yt else 'Mesh detail'
        close.sort(key=lambda i:feature(i,kind)[0]!=prefer)
    if kind=='backpack' and yt:
        close.sort(key=lambda i:feature(i,kind)[0] not in ('Laptop storage','Inside the bag'))
    elif angle and kind=='backpack' and re.search('TRIP|TRAVEL|PACKING',angle,re.I):
        close.sort(key=lambda i:feature(i,kind)[0] not in ('Boarding pass','On a suitcase'))
    size=capacity(product)
    opening,final,question={
        'pet_trailer':('A ride for two?', 'Bring your co-pilot?', 'Check the fit for your pet and bike.'),
        'pet':('Out together?', 'Where to next?', 'What size would you want to see?'),
        'bike':('Next ride?', 'Will it fit your bike?', 'Check your setup before ordering.'),
        'wheel':('Ready to roll?', 'Which route first?', 'Check the width before you order.'),
        'fold':('Short on space?', 'Where would it fit?', 'Compare the folded dimensions.'),
        'backpack':('A day in '+size+'?' if size else 'A one-bag day?', 'What goes in first?', 'What do you carry every day?'),
        'garment':('How does it sit?' if worn else 'How to style it?', 'Your next look?', 'Check the cut before picking a size.'),
        'headphones':('Train or desk?', 'Where would you listen?', 'What matters most on your commute?'),
    }.get(story,('Worth a closer look?', 'Your pick?', 'What would you want to see next?'))
    if yt and angle:
        opening=angle.capitalize()
    cover=((scenes+worn) if yt else (scenes[::-1]+worn)) or [main]
    shots=[]
    used=set()
    def photo(item,n,title,caption='',zoom=1):
        used.add(item['file'])
        shots.append((item,n,title,caption,zoom))
    def take(options):
        return next((i for i in options if i['file'] not in used), None)
    first=cover[0]
    photo(first,51 if yt else 34,opening,'')
    # Keep the actual packshot and one close view before the orbit.
    left=take((([main]+close) if yt else close+[main])+products)
    if left:
        title,caption=feature(left,kind) if left!=main else ('','')
        subject = size+' capacity' if size else {'garment':'The silhouette','pet_trailer':'The trailer',
            'pet':'A closer look','fold':'The full shape','bike':'The setup','wheel':'Side profile'}.get(story,'The design')
        photo(left,38 if yt else 27,title or subject,caption)
    right=take((close+[main] if yt else [main]+close)+products)
    if right:
        title,caption=feature(right,kind) if right!=main else ('','')
        photo(right,39 if yt else 28,title or (angle.capitalize() if angle and not yt else
              'The trailer' if story=='pet_trailer' else 'The shape'),caption)
    if len(shots)==1 and not wide_subject(main):
        photo(main,38 if yt else 29,'Up close',question,1.4)
    if model:
        shots.append((None,48,'In motion','3D STUDY',1))
    else:
        extra=take(close+products+scenes+worn)
        if extra:
            title,caption=feature(extra,kind)
            photo(extra,41 if yt else 32,title or 'A closer look',caption)
    alt=take(worn+scenes+close+products)
    if alt:
        title,caption=feature(alt,kind)
        if alt in scenes or alt in worn:
            title={'backpack':'On the move','garment':'The fit','headphones':'In use',
                   'pet_trailer':'Together outside','pet':'Out together','bike':'On the move'}.get(story,'In use')
            if kind=='other':
                caption=''
        photo(alt,44 if yt else 33,title or 'Another view',caption or ('How would you style it?' if kind=='garment' and alt in worn else ''))
    photo(main,56 if yt else 46,final,'Visit our channel profile' if yt else question)
    return shots


def palette(p):
    kind=p.get('category')
    colors={
        'garment':('221E25','F7F3EA','FF8052'),
        'headphones':('0A2929','F3F6ED','C8FA51'),
        'backpack':('151D2A','F4F3ED','FF7946'),
        'other':('1C2234','F9F6F0','B5C5FF'),
    }
    if re.search(r'\b(?:red|orange|coral|pink|rust)\b',str(p.get('color')),re.I):
        return '271B21','FFF3EA','FBC84F'
    if re.search(r'\b(?:blue|navy|indigo)\b',str(p.get('color')),re.I):
        return '142235','F3F5FC','76E5F3'
    return colors.get(kind,colors['other'])


def graphic(t,end,shot,index,total,p,yt,*,exact=False):
    item,length,headline,tag,zoom=shot
    dark,paper,accent=palette(p)
    spin=item is None
    finish=index==total-1
    first=index==0
    mode=(item or {}).get('_mode','studio')
    immersive=mode=='photo' and not finish
    detail=bool(item and item.get('role')=='detail')
    macro=detail and mode=='studio' and not finish
    bg=dark if spin else (accent if macro else item.get('_flat') or (accent if detail and not first else paper))
    ink='FFFFFF' if immersive or spin or (item or {}).get('_dark') else dark
    if macro:
        ink=dark
    lower,upper='',''
    if spin:
        # A wide, feathered pool of light separates dark bags and electronics
        # from the studio backdrop. Both it and the orbit live under the mesh.
        for k in range(28):
            size=185-k*4
            circle='m 0 360 b 0 -120 720 -120 720 360 720 840 0 840 0 360'
            lower+=line(t,end,rf'\an5\pos(360,608)\fscx{size}\fscy{size}\p1\1a&HFA&'+color('BDCEE3'),circle)
        for i in range(4):
            stroke=color(accent).replace(r'\1c',r'\3c')
            z=6+5*i
            path='m 0 65 b 0 -21 672 -21 672 65 672 151 0 151 0 65'
            lower+=line(t,end,rf'\an5\pos(360,612)\frz{z}\t(0,2000,\frz{z-38})\p1\bord2\1a&HFF&\3a&H62&'+stroke,path)
    elif immersive:
        # Soft scrim behind copy. No crop or title strip over the upper subject.
        for y in range(600,1280,10):
            opacity=min(1,(y-600)/405)
            alpha=round(255-203*opacity*opacity*(3-2*opacity))
            upper+=line(t,end,rf'\pos(0,{y})\p1\1a&H{alpha:02X}&'+color('080C14'),rect(720,10),1)
    elif mode=='cutout' and not detail:
        # A circular backlight behind alpha-cut packshots. It never covers the product.
        disc='m 0 0 b 0 -386 580 -386 580 0 580 386 0 386 0 0'
        top=562 if not finish else 586
        fade='24' if finish else 'A0'
        lower+=line(t,end,rf'\move(70,{top+42},70,{top},0,{round(1000*(end-t))})\p1\1a&H{fade}&'+color(accent),disc)
    name=clean(p.get('name'),72)
    tone=clean(p.get('color'),28)
    if tone.startswith('#'):
        tone=''
    title=headline if yt or exact else headline.upper()
    # Compact headlines sit on the image; studio cuts get a distinct top lockup.
    y=828 if immersive else 126
    title_size=91 if yt else 113
    x=48
    if spin:
        upper+=label(t,end,tag,x,92,27,accent)
    elif immersive:
        upper+=line(t,end,rf'\pos({x},806)\p1'+color(accent),rect(72,7),2)
    elif not first and not finish:
        upper+=line(t,end,rf'\pos({x},107)\p1'+color(ink),rect(54,6),2)
    if exact and units(title)>15 and ' ' in title:
        # Keep longer approved lines legible in the same title-safe area.
        cut=min((i for i,c in enumerate(title) if c==' '),
                key=lambda i:abs(units(title[:i])-units(title[i+1:])))
        lines=(title[:cut],title[cut+1:])
        sz=min(51,int(566/max(units(line_) for line_ in lines)))
        for j,text in enumerate(lines):
            upper+=label(t,end,text,x,y+j*54,sz,ink,10,not yt)
    else:
        upper+=label(t,end,title,x,y,title_size,ink,14,not yt)
    if first or finish or spin:
        sub=name
        small=tag if finish else (tone if not spin and tone.lower() not in name.lower() else '')
        if exact and finish and small==headline:
            small=''
    else:
        sub=tag or (name if headline!=name else tone)
        small=''
    if sub:
        upper+=label(t,end,sub,x,951 if immersive else 1016 if macro else 973,43 if first or finish else 38,ink,10)
    if small:
        upper+=label(t,end,small,x,1031,30,ink)
    if (spin or (not yt and index==1)) and index:
        # Restrict the wipe to a single stylistic pivot instead of every cut.
        upper+=line(t-.115,t+.115,r'\move(-610,-250,1130,-250)\frz-9\p1'+color(accent),rect(350,1960),4)
    return bg,lower,upper


def ff(ffmpeg,args,wd):
    proc=subprocess.run([ffmpeg,'-hide_banner','-v','error','-nostdin','-y',*args],cwd=wd,
                        stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=450)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode('utf8','replace')[-800:])


def inspect(ffmpeg,path):
    # Sample the actual corners so paper photos do not acquire a white box and
    # lifestyle photography can fill the portrait frame. Do not infer features.
    proc=subprocess.run([ffmpeg,'-v','error','-nostdin','-threads','1','-filter_threads','1',
        '-i',str(path),'-vf','scale=36:36:flags=area,format=rgba','-frames:v','1','-threads','1',
        '-f','rawvideo','pipe:1'],capture_output=True,timeout=90)
    if proc.returncode or len(proc.stdout)!=36*36*4:
        raise RuntimeError('无法解码商品图片 '+path.name)
    def pixel(x,y):
        offset=(y*36+x)*4
        return proc.stdout[offset:offset+4]
    corners=[pixel(x,y) for x in (0,1,34,35) for y in (0,1,34,35)]
    if sum(c[3]<85 for c in corners)>=4:
        return {'_mode':'cutout'}
    rgb=[round(sum(x)/len(x)) for x in list(zip(*corners))[:3]]
    if max(abs(c[i]-rgb[i]) for c in corners for i in range(3))<=14:
        return {'_mode':'studio','_flat':'%02X%02X%02X'%tuple(rgb),'_dark':sum(rgb)<385}
    return {'_mode':'photo'}


def compose(ffmpeg,folder,p,yt,model,trends,*,previous=None):
    folder=Path(folder).resolve()
    output='YouTube-Shorts' if yt else 'TikTok'
    ideas=[r for r in (trends or {}).get('items',[]) if isinstance(r,dict) and
           re.fullmatch(r'[a-zA-Z .!?-]{3,22}',str(r.get('angle',''))) and
           str(r.get('url','')).startswith('https://') and r.get('source') and r.get('date')]
    angle=ideas[0]['angle'] if ideas else ''
    frames_dir=folder/'model'/'frames'
    model=bool(model and all((frames_dir/f'{i:04d}.png').is_file() for i in range(1,25)))
    if previous is None:
        shots=plan(p,model,yt,angle)
    else:
        # A revision follows the saved shot list, even when today's automatic
        # shot planner would select different photos or a different opening.
        photos={item['file']:item for item in p['images']}
        shots=[]
        for entry in previous:
            item=None if entry['source']=='model/frames/%04d.png' else photos[entry['source']]
            zoom=entry.get('zoom',1.4 if entry['headline']=='Up close' else 1)
            shots.append((item,round((entry['end']-entry['start'])*FPS),
                          entry['headline'],entry['shot'],zoom))
    total=sum(i[1] for i in shots)
    frames=0
    inputs,filters,timeline=[],[],[]
    front,behind=BASE,BASE
    appearances={}
    with tempfile.TemporaryDirectory(dir=folder) as wd:
        for i,shot in enumerate(shots):
            item,n,title,tag,zoom=shot
            start,stop=frames/FPS,(frames+n)/FPS
            if item:
                source=item['file']
                path=(folder/source).resolve()
                if folder not in path.parents or not path.is_file():
                    raise RuntimeError('项目中缺少图片 '+path.name)
                if source not in appearances:
                    appearances[source]=inspect(ffmpeg,path)
                item={**item,**appearances[source]}
                if wide_subject(item) and item['_mode']!='cutout':
                    # Keep wheel, handle and extension endpoints visible at both edges.
                    dark=item['_mode']=='photo'
                    item.update(_mode='wide',_flat=item.get('_flat') or palette(p)[0 if dark else 1],
                                _dark=dark or item.get('_dark',False))
                shot=(item,n,title,tag,zoom)
            exact=bool(previous and (previous[i].get('hook') or previous[i].get('cta')))
            bg,lower,upper=graphic(start,stop,shot,i,len(shots),p,yt,exact=exact)
            front+=upper
            behind+=lower
            duration=str(n/FPS)
            xx,yy='(W-w)/2','(H-h)/2-40'
            if item:
                inputs+=['-threads','1','-i',str(path)]
                immersive=item['_mode']=='photo' and i!=len(shots)-1
                direction=1 if i%2==0 else -1
                if immersive:
                    # Portrait centre crop gives photographs a slow camera pan.
                    # Wide product details retain their full width and top edge.
                    wide=item.get('width',1)/max(1,item.get('height',1))>1.28
                    if wide and item.get('role')=='detail':
                        sizing='scale=810:786:force_original_aspect_ratio=increase:flags=lanczos'
                        yy='0'
                        bg='080C14'
                    else:
                        sizing='scale=760:1320:force_original_aspect_ratio=increase:flags=lanczos'
                        yy='(H-h)/2'
                    xx=f'(W-w)/2+{direction}*20*(1-2*n/{n})'
                elif item['_mode']=='studio' and item.get('role')=='detail' and i!=len(shots)-1:
                    sizing='scale=770:766:force_original_aspect_ratio=increase:flags=lanczos,crop=770:766'
                    yy='228'
                    xx=f'(W-w)/2+{direction}*22*(1-2*n/{n})'
                elif zoom>1 and not wide_subject(item):
                    sizing='scale=1100:1100:force_original_aspect_ratio=increase:flags=lanczos,crop=720:728'
                else:
                    w=680 if wide_subject(item) else 840 if item.get('role')=='model' else 728 if i!=len(shots)-1 else 700
                    sizing=f'scale={w}:745:force_original_aspect_ratio=decrease:flags=lanczos'
                    yy+=f'+{direction}*10*cos(PI*n/{n})'
                filters.append(f'[{i}:v]{sizing},format=rgba,setsar=1[im{i}]')
            else:
                source='model/frames/%04d.png'
                inputs+=['-threads','1','-framerate','12','-start_number','1','-i',str(folder/source)]
                filters.append(f'[{i}:v]scale=732:732:flags=lanczos,format=rgba,setsar=1,fps=24[im{i}]')
            base=f'color=c=0x{bg}:s=720x1280:r=24:d={duration},format=rgba'
            if lower:
                base+=f',setpts=PTS+{start}/TB,ass=under.ass,setpts=PTS-STARTPTS'
            filters.append(base+f'[base{i}]')
            filters.append(f"[base{i}][im{i}]overlay=x='{xx}':y='{yy}':format=auto,format=yuv420p,trim=end_frame={n},setpts=PTS-STARTPTS[o{i}]")
            record=dict(start=start,end=stop,source=source,headline=title,shot=tag,
                        role=item.get('role','product') if item else '3d')
            if zoom!=1:
                record['zoom']=zoom
            if previous is not None:
                for key in ('hook','cta','topicSource'):
                    if key in previous[i]:
                        record[key]=previous[i][key]
            elif angle and title.casefold()==angle.casefold():
                record['topicSource']=ideas[0]['url']
            timeline.append(record)
            frames+=n
        (Path(wd)/'under.ass').write_text(behind,encoding='utf-8')
        (Path(wd)/'over.ass').write_text(front,encoding='utf-8')
        filters.append(''.join(f'[o{i}]' for i in range(len(shots)))+f'concat=n={len(shots)}:v=1:a=0,ass=over.ass,format=yuv420p[video]')
        path=Path(wd)/'film.mp4'
        ff(ffmpeg,['-filter_complex_threads','3',*inputs,'-filter_complex',';'.join(filters),'-map','[video]','-an',
                   '-frames:v',str(total),'-c:v','libx264','-threads','3','-crf','17','-preset','veryfast','-movflags','+faststart',str(path)],wd)
        ff(ffmpeg,['-xerror','-threads','2','-i',str(path),'-f','null','-'],wd)
        points='+'.join('eq(n\\,%d)'%int((q['start']+q['end'])*12) for q in timeline)
        cols=3 if len(shots)>4 or len(shots)==3 else 2
        tile=f'{cols}x{math.ceil(len(shots)/cols)}'
        ff(ffmpeg,['-filter_threads','2','-threads','1','-i',str(path),'-vf',f'select={points},scale=216:384,tile={tile}','-frames:v','1','-q:v','2',str(folder/(output+'-check.jpg'))],wd)
        (folder/(output+'-shots.json')).write_text(json.dumps(timeline,indent=2,ensure_ascii=False),encoding='utf-8')
        path.replace(folder/(output+'.mp4'))
    return output+'.mp4'
