"""Silent social edits from supplied photos and an optional rendered 3D turntable."""
import hashlib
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
HERE = Path(__file__).resolve().parent
# Only these built-in keys can select filters or artwork. A campaign keeps
# its own validated copy, so revisions also work after a package upgrade.
STYLES = {
    # Title, xfade, colour of the light, lead-in frames, dissolve frames
    'dive': ('高空俯冲','smoothdown','83FBD5',23,7),
    'drift': ('飞车破空','smoothright','FFB365',22,6),
    'splash': ('冰浪瞬间','circleopen','A4F4FF',25,8),
    'camp': ('山野入夜','fadeblack','FFBF73',28,10),
    'rocket': ('精准着陆','vertopen','FFD191',26,7),
    'cover': ('湖畔晨光','fadewhite','FFE7B1',24,10),
}
ART_FILE = 'opener.jpg'
SEQUENCE = 'model/frames/%04d.png'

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
    # A folded-back canopy is not evidence of a collapsed stroller frame.
    if re.search(r'\bcanopy\b',alt,re.I) and (
            item.get('role')=='detail' or
            re.search(r'\b(?:canopy (?:shown |is )?folded|folded(?: back)? canopy)\b',alt,re.I)):
        return 'The canopy','Take a closer look at the canopy.'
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


def campaign_photos(data,photos):
    """Prioritise gallery captions matching the approved copy, never reference media."""
    def words(text):
        return set(re.findall(r'[a-z]{3,}',text.lower())) - {
            'the','and','your','this','with','you','what','how','from','for','look','see','take','more'}
    focus=words(data['hook']+' '+data['headline'])
    details=words(data['subline']+' '+data['cta'])
    def rank(item):
        alt=clean(item.get('alt'),350)
        tokens=words(alt)
        location=bool(re.search(r'\b(?:using|riding|walking|worn|wearing|forest|beach|shore|street|outdoors)\b',alt,re.I))
        return -len(tokens & focus),-len(tokens & details),not location
    return sorted(photos,key=rank)


def _campaign_plan(data,main,products,close,scenes,worn,kind,model,yt):
    """Apply the chosen structure to this gallery. Do not reuse reference media."""
    method=data['method']
    language=data.get('language','en')
    # In a localized brief keep authored lines and avoid inferred English copy.
    labels={
        'es':('Otro ángulo','Detalle','De cerca','Vista 3D','MODELO 3D','En contexto'),
        'de':('Andere Perspektive','Detail','Nahaufnahme','3D-Ansicht','3D-MODELL','Im Einsatz'),
    }.get(language,('Another angle','Detail','A closer look','In motion','3D STUDY','In use'))
    another,detail,closeup,orbit_title,orbit_caption,scene=labels
    lived=campaign_photos(data,scenes+worn if yt else (scenes+worn)[::-1])
    close=campaign_photos(data,close)
    unnamed=0
    shots=[]
    used=set()
    def photo(options,n,headline='',*,required=False,macro=False,closing=False,alternate=False):
        nonlocal unnamed
        item=next((o for o in options if o['file'] not in used),None)
        if item is None:
            if not required:
                return
            item=main
        title,caption=feature(item,kind) if language=='en' else ('','')
        if language=='en' and item.get('role')=='detail' and item.get('displayLabel'):
            title,caption=clean(item['displayLabel'],32),''
        elif alternate and item.get('role')!='detail':
            title=another
        if not title and language=='en':
            for pattern,label_ in ((r'nozzle','The nozzle'),(r'intake grille','The air intake'),
                                   (r'low mode','Low angle'),(r'load hook','The load hook'),
                                   (r'cross body strap','Over the shoulder'),(r'side pocket','Side pocket')):
                if re.search(r'\b'+pattern+r'\b',clean(item.get('alt'),350),re.I):
                    title=label_
                    break
        if not headline and not title and item.get('role')=='detail':
            unnamed+=1
            title=f'{detail} {unnamed:02d}'
        if closing or item in lived:
            caption=''
        zoom=1.4 if macro and item==main and not wide_subject(item) else 1
        shots.append((item,n,headline or title or closeup,caption,zoom))
        used.add(item['file'])
    def orbit():
        if model:
            shots.append((None,48,orbit_title,orbit_caption,1))
        else:
            photo(products+close+lived,38 if yt else 30,alternate=True)
    start={'demo':[main], 'scene':lived+[main],
           'problem':campaign_photos(data,close+lived)+[main]}.get(method,[])
    photo(start,64 if yt else 50,data['hook'],required=True)
    if method=='problem':
        photo([main]+products,44 if yt else 32,data['headline'],required=True,macro=main['file'] in used)
        photo(close,43 if yt else 34,required=bool(close),macro=True)
        orbit()
        photo(lived,42 if yt else 30,scene)
    elif method=='demo':
        photo(close+products,48 if yt else 37,required=True,macro=True)
        photo(close+products,41 if yt else 31)
        orbit()
        photo(lived+[main],48 if yt else 34,data['headline'],required=True)
    elif method=='scene':
        photo(lived+products,52 if yt else 42,data['headline'],required=True,macro=not lived)
        orbit()
        photo(close+products,43 if yt else 33,required=True,macro=True)
        photo(lived,38 if yt else 28,scene)
    else:
        raise ValueError('未知的营销方法。')
    photo([main],61 if yt else 51,data['cta'],required=True,closing=True)
    return shots


def plan(product,model,yt,angle,*,style=None,campaign=None):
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
        title=feature(i,kind)[0] or i['file']
        # Keep the feature order. A full view mentioning wheels is a weaker
        # match than a wheel close-up, even when the full view is larger.
        preferred='product' if title=='The fold' else 'detail'
        if title not in unique or (unique[title].get('role')!=preferred and i.get('role')==preferred):
            unique[title]=i
    close=list(unique.values())
    if story=='stroller':
        priority={'The fold':0 if yt else 1,'Wheel detail':1 if yt else 0}
        close.sort(key=lambda i:priority.get(feature(i,kind)[0],2))
    if story=='pet_trailer':
        prefer='The bike connection' if yt else 'Mesh detail'
        close.sort(key=lambda i:feature(i,kind)[0]!=prefer)
    if kind=='backpack' and yt:
        close.sort(key=lambda i:feature(i,kind)[0] not in ('Laptop storage','Inside the bag'))
    elif angle and kind=='backpack' and re.search('TRIP|TRAVEL|PACKING',angle,re.I):
        close.sort(key=lambda i:feature(i,kind)[0] not in ('Boarding pass','On a suitcase'))
    if campaign:
        return _campaign_plan(campaign,main,products,close,scenes,worn,kind,model,yt)
    size=capacity(product)
    opening,final,question={
        'pet_trailer':('A ride for two?', 'Bring your co-pilot?', 'Check the fit for your pet and bike.'),
        'stroller':('Out for a stroll?', 'Room in the trunk?', 'Check the dimensions against your storage space.'),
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
    # Match the 3D silhouette to an actual product shot immediately after
    # the opening. The later lifestyle shot still shows the product in use.
    first=main if style else cover[0]
    photo(first,51 if yt else 34,opening,'')
    # Keep the actual packshot and one close view before the orbit.
    left=take((([main]+close) if yt else close+[main])+products)
    if left:
        title,caption=feature(left,kind) if left!=main else ('','')
        subject = size+' capacity' if size else {'garment':'The silhouette','pet_trailer':'The trailer','stroller':'The stroller',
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
            title={'backpack':'On the move','garment':'The fit','headphones':'In use','stroller':'On a walk',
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
    # Detail shots have a lower image edge. Reserve the full animated name
    # line before the colour, including the initial ten-pixel reveal.
    sub_y=951 if immersive else 1016 if macro else 973
    if sub:
        upper+=label(t,end,sub,x,sub_y,43 if first or finish else 38,ink,10)
    if small:
        upper+=label(t,end,small,x,max(1031,sub_y+62),30,ink)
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


def prepare_opener(ffmpeg,folder,style,notes):
    """Snapshot a bundled illustration. Never use the sample bottle as a backdrop."""
    if style not in STYLES:
        raise ValueError('未知的短片创意。')
    if style=='cover':
        return dict(style='cover',title=STYLES['cover'][0],background='product')
    directory=HERE/'openers'
    if not directory.exists() and HERE.name=='production':
        directory=HERE.parent/'public'/'art'
    artwork=directory/(style+'.jpg')
    copy=folder/ART_FILE
    try:
        if (directory.is_symlink() or artwork.is_symlink() or not artwork.is_file()
                or not 0<artwork.stat().st_size<=4*1024*1024):
            raise ValueError('缺少插画')
        data=artwork.read_bytes()
        if not data.startswith(b'\xff\xd8\xff'):
            raise ValueError('无法识别插画')
        copy.write_bytes(data)
        inspect(ffmpeg,copy)
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError):
        copy.unlink(missing_ok=True)
        notes.append('未取得可用的「'+STYLES[style][0]+'」插画，已改用本商品实拍柔光开场。')
        return prepare_opener(ffmpeg,folder,'cover',notes)
    return dict(style=style,title=STYLES[style][0],background=ART_FILE,
                sha256=hashlib.sha256(data).hexdigest())


def opening_spec(style,model,yt):
    _,transition,_,lead,blend=STYLES[style]
    # The product appears within the first second even without a mesh.
    return dict(style=style,transition=transition,leadFrames=(lead if model else lead//2)+(4 if yt else 0),
                blendFrames=blend,foreground=SEQUENCE if model else None)


def atmospheric_light(style,length,model):
    """Timed light and particles on the illustration, always behind the mesh."""
    _,_,tint,_,_=STYLES[style]
    end=length/FPS
    result=BASE
    if model:
        wash='FFE7BC' if style=='cover' else '071321'
        result+=line(0,end,r'\pos(0,0)\p1\1a&HFF&\t(130,490,\1a&H56&)'+color(wash),rect(720,1280))
        # A soft, concentric pool behind the product separates dark surfaces
        # from the location. All animation uses the same source clock.
        for i in range(24):
            r=474-14*i
            k=round(.5523*r)
            disc=(f'm {r} 0 b {r+k} 0 {2*r} {r-k} {2*r} {r} {2*r} {r+k} {r+k} {2*r} {r} {2*r} '
                  f'{r-k} {2*r} 0 {r+k} 0 {r} 0 {r-k} {r-k} 0 {r} 0')
            result+=line(.22,end,rf'\pos({360-r},{631-r})\p1\fad(280,0)\1a&HF9&'+color(tint),disc)
    if style in ('dive','drift'):
        for i in range(15):
            q=(i*137)%720
            height=95+23*(i%6)
            if style=='dive':
                move=rf'\move({q},1330,{q},-280)'
                path=rect(2+i%3,height)
            else:
                move=rf'\move(850,{q+283},-360,{q+196})'
                path=rect(height,3+i%4)
            result+=line(.028*i,min(end,.028*i+.45),move+r'\p1\fad(60,80)\1a&H58&'+color(tint),path)
    elif style=='splash':
        for t in (.09,.26,.42):
            ring='m 90 0 b 140 0 180 40 180 90 180 140 140 180 90 180 40 180 0 140 0 90 0 40 40 0 90 0'
            result+=line(t,end,r'\an5\pos(360,640)\p1\bord2\1a&HFF&\3a&H59&\fad(80,170)'
                         +r'\t(0,580,\fscx700\fscy700)'+color(tint).replace(r'\1c',r'\3c'),ring)
    elif style=='camp':
        for i in range(30):
            x,y=(i*193)%720,600+(i*61)%622
            result+=line(.013*i,end,rf'\move({x},{y},{x+43},{y-125-i*6})\p1\fad(110,210)'
                         +color(tint),rect(2+i%3,4+i%6))
    elif style=='rocket':
        for x in (72,648):
            result+=line(.1,end,rf'\move({x},223,{x},842,0,560)\p1\fad(70,170)'
                         +color(tint),rect(3,102))
        for t in (.25,.4):
            result+=line(t,end,r'\an5\pos(360,899)\p1\bord3\1a&HFF&\3a&H55&\fad(60,220)'
                         +r'\t(0,640,\fscx380\fscy380)'+color(tint).replace(r'\1c',r'\3c'),
                         'm 120 0 b 280 0 280 36 120 36 -40 36 -40 0 120 0')
    else:
        # A warm shaft of light over the current product, no sample artwork.
        for i in range(15):
            x=i*26
            result+=line(0,end,rf'\move({x-637},-130,{x+590},-130)\frz-14\p1\1a&HF6&'
                         +color(tint),rect(510-i*24,1740))
    return result


def add_opener(spec,folder,wd,inputs,filters,index,product_path):
    """Render an animated plate and the product's own turntable, then reveal its photo."""
    style=spec['style']
    lead=spec['leadFrames']
    blend=spec['blendFrames']
    length=lead+blend
    model=bool(spec['foreground'])
    # Whole-image camera moves on fixed illustrations. The foreground rotation
    # is produced by Blender's actual frames, never a warped product photo.
    background=folder/ART_FILE if style!='cover' else product_path
    inputs+=['-threads','1','-i',str(background)]
    t=f'(on/{length-1})'
    zoom,x,y={
        'dive':(f'1+0.48*{t}*{t}','0.50',f'0.15+0.83*{t}'),
        'drift':('1.015',f'0.78-0.62*{t}','0.5'),
        'splash':(f'1+0.44*(1-{t})*(1-{t})','0.5','0.45'),
        'camp':(f'1+0.13*{t}',f'0.36+0.08*{t}','0.59'),
        'rocket':('1.18','0.5',f'1-(1-{t})*(1-{t})'),
        'cover':(f'1.15-0.14*{t}','0.5','0.5'),
    }[style]
    # Bound intermediates for unusual product aspect ratios. The actual product
    # photo is shown uncut after this soft-focus background.
    raw=f'[{index}:v]'
    if style=='cover':
        # Matte transparent photos onto warm paper before blurring so their
        # hidden RGB values do not introduce a black frame or a second SKU.
        filters.append(raw+'scale=616:1040:force_original_aspect_ratio=decrease:flags=lanczos,format=rgba[softpic]')
        filters.append('color=c=0xF8F0DE:s=720x1280:r=24,trim=end_frame=1[paper]')
        raw='[paper][softpic]overlay=(W-w)/2:(H-h)/2:format=auto,'
        base='format=yuv444p'+(',gblur=sigma=78:steps=3' if model else '')
    else:
        base='scale=1080:1920:force_original_aspect_ratio=increase:flags=bicubic'
    camera=(f"zoompan=z='{zoom}':x='(iw-iw/zoom)*({x})':y='(ih-ih/zoom)*({y})':"
            f"d={length}:fps={FPS}:s=720x1280")
    # Landscape art needs a portrait-sized crop that travels across the
    # landscape. zoompan alone would squeeze the whole frame to portrait.
    if style not in ('cover','rocket'):
        base='scale=3420:1924:flags=bicubic'
        camera=(f"zoompan=z='{zoom}':x='(iw-iw/zoom)*({x})':y='(ih-ih/zoom)*({y})':"
                f"d={length}:fps={FPS}:s=2276x1280,"
                f"crop=720:1280:x='(iw-ow)*({x.replace('on','n')})':y=0")
    (Path(wd)/'light.ass').write_text(atmospheric_light(style,length,model),encoding='utf-8')
    focus=''
    if model and style!='cover':
        focus=','.join(f"gblur=sigma={s}:enable='gte(n,{n})'" for s,n in ((2,7),(5,9),(10,12)))+','
    filters.append(f'{raw}{base},{camera},setsar=1,format=yuv444p,{focus}ass=light.ass[plate]')
    if model:
        inputs+=['-threads','1','-framerate','18','-start_number','1','-i',str(folder/SEQUENCE)]
        # Hold the last available transparent frame on slower, longer editions.
        filters.append(f'[{index+1}:v]scale=676:676:flags=lanczos,format=rgba,setsar=1,fps=24[mesh]')
        # Camera-locked movement. The last third is clear for silhouette inspection.
        u=f'clip((n-4)/{lead-9},0,1)'
        back=f'pow(1-{u},3)'
        x,y={
            'dive': ('0',f'-1060*{back}+36*sin(PI*{u})'),
            'drift': (f'-805*{back}',f'-56*sin(PI*{u})'),
            'splash': ('0',f'1030*{back}-62*sin(PI*{u})'),
            'camp': (f'785*{back}',f'28*{back}'),
            'rocket': ('0',f'-1060*pow(1-{u},2)+23*sin(PI*{u})'),
            'cover': ('0',f'64*{back}'),
        }[style]
        filters.append(f"[plate][mesh]overlay=x='(W-w)/2+({x})':y='(H-h)/2+({y})':format=auto[hero]")
    source='hero' if model else 'plate'
    # xfade requires identical SAR, rate, pixel format, and time base.
    filters.append(f'[{source}]format=yuv444p,settb=1/{FPS},setpts=N[opening]')
    filters.append(f'[o0]format=yuv444p,settb=1/{FPS},setpts=N[clean]')
    filters.append(f"[opening][clean]xfade=transition={spec['transition']}:duration={blend/FPS:.6f}:"
                   f"offset={lead/FPS:.6f},format=yuv420p[styled]")


def compose(ffmpeg,folder,p,yt,model,trends,*,previous=None,style=None,campaign=None):
    folder=Path(folder).resolve()
    output='YouTube-Shorts' if yt else 'TikTok'
    if p.get('motion'):
        if __package__:
            from . import motion
        else:
            import motion
        return motion.compose(ffmpeg,folder,p,output,campaign=campaign,previous=previous)
    ideas=[r for r in (trends or {}).get('items',[]) if isinstance(r,dict) and
           re.fullmatch(r'[a-zA-Z .!?-]{3,22}',str(r.get('angle',''))) and
           str(r.get('url','')).startswith('https://') and r.get('source') and r.get('date')]
    angle=ideas[0]['angle'] if ideas else ''
    frames_dir=folder/'model'/'frames'
    model=bool(model and all((frames_dir/f'{i:04d}.png').is_file() for i in range(1,25)))
    if style is not None and style not in STYLES:
        raise ValueError('未知的短片创意。')
    opener=opening_spec(style,model,yt) if style else None
    lead=opener['leadFrames'] if opener else 0
    if previous is None:
        shots=plan(p,model,yt,'' if campaign else angle,style=style,campaign=campaign)
    else:
        # A revision follows the saved shot list, even when today's automatic
        # shot planner would select different photos or a different opening.
        photos={item['file']:item for item in p['images']}
        shots=[]
        if previous[0].get('opener')!=opener:
            raise ValueError('原项目的开场创意与分镜不一致。')
        for j,entry in enumerate(previous):
            item=None if entry['source']=='model/frames/%04d.png' else photos[entry['source']]
            zoom=entry.get('zoom',1.4 if entry['headline']=='Up close' else 1)
            n=round((entry['end']-entry['start'])*FPS)-(lead if j==0 else 0)
            if n<=0 or (opener and j==0 and n<=opener['blendFrames']):
                raise ValueError('原分镜时长不足以还原创意。')
            shots.append((item,n,entry['headline'],entry['shot'],zoom))
    total=sum(i[1] for i in shots)+lead
    frames=0
    inputs,filters,timeline=[],[],[]
    front,behind=BASE,BASE
    appearances={}
    with tempfile.TemporaryDirectory(dir=folder) as wd:
        for i,shot in enumerate(shots):
            item,n,title,tag,zoom=shot
            length=n+(lead if i==0 else 0)
            start,stop=frames/FPS,(frames+length)/FPS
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
            exact=bool((campaign and title in (campaign['hook'],campaign['headline'],campaign['cta']))
                       or previous and (previous[i].get('hook') or previous[i].get('cta') or previous[i].get('campaignTitle')))
            caption_start=(lead+opener['blendFrames'])/FPS if opener and i==0 else start
            bg,lower,upper=graphic(caption_start,stop,shot,i,len(shots),p,yt,exact=exact)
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
            if opener and i==0:
                record['opener']=opener
                record['headlineStart']=caption_start
            if zoom!=1:
                record['zoom']=zoom
            if previous is not None:
                for key in ('hook','cta','topicSource','method','campaignTitle'):
                    if key in previous[i]:
                        record[key]=previous[i][key]
            elif campaign:
                record['method']=campaign['method']
                if i==0:
                    record['hook']=title
                elif i==len(shots)-1:
                    record['cta']=title
                elif title==campaign['headline']:
                    record['campaignTitle']=True
            elif angle and title.casefold()==angle.casefold():
                record['topicSource']=ideas[0]['url']
            timeline.append(record)
            frames+=length
        (Path(wd)/'under.ass').write_text(behind,encoding='utf-8')
        (Path(wd)/'over.ass').write_text(front,encoding='utf-8')
        if opener:
            add_opener(opener,folder,wd,inputs,filters,len(shots),folder/timeline[0]['source'])
        first='[styled]' if opener else '[o0]'
        filters.append(first+''.join(f'[o{i}]' for i in range(1,len(shots)))+f'concat=n={len(shots)}:v=1:a=0,ass=over.ass,format=yuv420p[video]')
        path=Path(wd)/'film.mp4'
        ff(ffmpeg,['-filter_complex_threads','3',*inputs,'-filter_complex',';'.join(filters),'-map','[video]','-an',
                   '-frames:v',str(total),'-c:v','libx264','-threads','3','-crf','17','-preset','veryfast','-movflags','+faststart',str(path)],wd)
        ff(ffmpeg,['-xerror','-threads','2','-i',str(path),'-f','null','-'],wd)
        samples=[int((q.get('headlineStart',q['start'])+q['end'])*12) for q in timeline]
        if opener:
            samples[:0]=[2,lead-2]
        points='+'.join('eq(n\\,%d)'%frame for frame in samples)
        cols=4 if len(samples)>6 else 3 if len(samples)>4 or len(samples)==3 else 2
        tile=f'{cols}x{math.ceil(len(samples)/cols)}'
        ff(ffmpeg,['-filter_threads','2','-threads','1','-i',str(path),'-vf',f'select={points},scale=216:384,tile={tile}','-frames:v','1','-q:v','2',str(folder/(output+'-check.jpg'))],wd)
        (folder/(output+'-shots.json')).write_text(json.dumps(timeline,indent=2,ensure_ascii=False),encoding='utf-8')
        path.replace(folder/(output+'.mp4'))
    return output+'.mp4'


WIDE_BASE = BASE.replace('PlayResX: 720', 'PlayResX: 1280').replace('PlayResY: 1280', 'PlayResY: 720')


def _wide_width(text):
    # The regular upright face is less condensed than the portrait display
    # face. All-wide identifiers such as "mmm" still need a safe right edge.
    return units(text)+sum(.28 if c=='m' else .17 if c=='w' else .10 if c in 'fjt' else 0 for c in text)


def _wide_wrap(text, width, height, maximum):
    """Fit the complete line with the same safe area for Windows and macOS fonts."""
    words = text.split()
    if not words:
        return 0, []
    longest=max(_wide_width(s) for s in words)
    for size in range(maximum, 11, -1):
        limit = width / size
        # Smaller display type is preferable to breaking an ordinary word.
        if size>34 and longest>limit:
            continue
        rows, row = [], ''
        for word in words:
            if row and _wide_width(row+' '+word) > limit:
                rows.append(row)
                row = ''
            # A long unbroken model number still belongs in the frame.
            while _wide_width(word) > limit:
                end = next(i for i in range(1,len(word)+1) if _wide_width(word[:i]) > limit)-1
                rows.append(word[:end])
                word = word[end:]
            row = (row+' '+word).strip()
        if row:
            rows.append(row)
        if maximum>50 and len(rows)>2 and len(text)<=26 and size>48:
            continue
        if len(rows)*size <= height:
            return size, rows
    raise RuntimeError('横版字幕过长，请缩短文字。')


def _wide_copy(start, stop, p, record, index, count, reverse, dark, accent):
    """A separate, title-safe column leaves the full visual pane unobstructed."""
    x = 804 if reverse else 76
    width = 410 if reverse else 470
    ink, soft, rail = ('FAFBFC','CAD4DE','465565') if dark else ('17202B','465360','D1D7DC')
    def words(text,y,size,tone,bold=True,motion=False):
        face='Hiragino Sans' if re.search('[\u3000-\u9fff]',text) else 'Helvetica Neue'
        pose = rf'\move({x},{y+14},{x},{y},0,240)' if motion else rf'\pos({x},{y})'
        tags = pose+rf'\fn{face}\fs{size}\b{700 if bold else 400}'+color(tone)
        return line(start,stop,tags,text,3)
    def bar(left,y,w,h,tone):
        return line(start,stop,rf'\pos({left},{y})\p1'+color(tone),rect(w,h),2)

    name=clean(p.get('name'),120).upper()
    top_size, top = _wide_wrap(name,width,65,24)
    result=''.join(words(s,62+j*top_size,top_size,ink) for j,s in enumerate(top))
    title = clean(record['headline'],120)
    subtitle = clean(record.get('subtitle',''),120)
    size, rows = _wide_wrap(title,width,247 if subtitle else 330,85)
    small, extra = _wide_wrap(subtitle,width,122,32)
    y = 357 - (len(rows)*size + len(extra)*small + (28 if extra else 0))//2
    result += bar(x,y-31,65,7,accent)
    for row in rows:
        result += words(row,y,size,ink,motion=True)
        y+=size
    for j,row in enumerate(extra):
        result += words(row,y+25+j*small,small,soft,False,True)
    result += words(f'{index+1:02d}   /   {count:02d}',613,23,soft)
    span = width - 108
    result += bar(x+108,624,span,3,rail)
    result += bar(x+108,624,round(span*(index+1)/count),3,accent)
    return result


def _wide_plan(product,model,campaign,previous=None):
    if previous is not None:
        # Keep approved framing, copy and timing on a channel-only revision.
        return [dict(shot) for shot in previous]
    cuts=plan(product,model,True,'',campaign=campaign)
    used={item['file'] for item,*_ in cuts if item}
    alternate=next((pic for pic in product['images'] if pic.get('role')=='product'
                    and pic['file'] not in used and not lifestyle(pic)),None)
    records=[]
    cursor=0
    for i,(item,n,title,tag,zoom) in enumerate(cuts):
        first, last = i==0, i==len(cuts)-1
        if i==len(cuts)-2 and alternate and item and item==cuts[-1][0]:
            item=alternate
        role = item.get('role','product') if item else '3d'
        subtitle = campaign['subline'] if first else tag
        if last or subtitle==title:
            subtitle=''
        # Allow time to read longer hooks and the supporting sentence. A 24-image
        # turntable always runs for exactly two seconds without repeating its seam.
        if item:
            n=max(n+8, min(168, 35+6*(len(title.split())+len(subtitle.split()))))
        record=dict(source=item['file'] if item else SEQUENCE, start=cursor/FPS,
                    end=(cursor+n)/FPS, headline=title, shot=tag, subtitle=subtitle,
                    role=role, method=campaign['method'], layout='landscape')
        if zoom!=1:
            record['zoom']=zoom
        if first:
            record['hook']=title
        elif last:
            record['cta']=title
        elif title==campaign['headline']:
            record['campaignTitle']=True
        records.append(record)
        cursor+=n
    return records


def _wide_orbit(start, stop, accent):
    """Backlight and a turning outline on the studio wall, behind the real mesh."""
    lines=[]
    disc='m 0 310 b 0 -103 620 -103 620 310 620 723 0 723 0 310'
    for j in range(28):
        scale=146-4*j
        lines.append(line(start,stop,rf'\an5\pos(906,346)\fscx{scale}\fscy{scale}\p1\1a&HF7&'
                          +color('B9CCE2'),disc))
    stroke=color(accent).replace(r'\1c',r'\3c')
    for i in range(3):
        angle=6+8*i
        lines.append(line(start,stop,rf'\an5\pos(906,367)\frz{angle}\fscy35\t(0,2000,\frz{angle-32})'
                          +r'\p1\bord2\1a&HFF&\3a&H65&'+stroke,disc))
    return ''.join(lines)


def _wide_stage(product, shot, item, index, count, frames, dark, paper):
    """Return native 16:9 camera framing. Only intentional detail shots crop the product."""
    orbit = item is None
    detail = not orbit and 0<index<count-1 and (shot['role']=='detail' or shot.get('zoom',1)>1)
    scene = not orbit and item['_mode']=='photo' and (shot['role'] in ('scene','model') or detail)
    reverse = bool(detail and index%2 or scene and index%2)
    # New shots alternate the position of copy. A revision inherits that decision.
    reverse = shot.setdefault('copySide','right' if reverse else 'left')=='right'
    pace = f'cos(PI*n/{frames})'
    move = (1 if index%2 else -1)
    pane = 736 if reverse else 708
    center = pane//2 if reverse else 1280-pane//2
    x,y = f'{center}-w/2+{move}*14*{pace}', '(H-h)/2'
    crop = False
    if orbit:
        scale = 'scale=706:706:force_original_aspect_ratio=decrease:flags=lanczos,fps=24'
        return dark,scale,'906-w/2',y,False,True,''
    bg = item.get('_flat') or paper
    on_dark = item.get('_dark',False)
    if (detail or scene) and not wide_subject(item) and item['_mode']!='cutout':
        # These two original renders have known optical centres. Move in on
        # the nozzle and rear grille, rather than the centre of the handle.
        target = {'nozzle':(.39,.30),'rear':(.57,.30)}.get(item.get('view')) if product.get('modelType')=='jetfan' else None
        if target:
            scale='scale=1320:1320:force_original_aspect_ratio=increase:flags=lanczos'
            x=f'{center}-w*{target[0]}+{move}*19*{pace}'
            y=f'16-h*{target[1]}+H/2'
        else:
            scale=f'scale={pane+60}:768:force_original_aspect_ratio=increase:flags=lanczos'
        crop=True
    else:
        # Hero photos and wide subjects keep their native aspect and endpoints.
        scale=f'scale={pane-30}:696:force_original_aspect_ratio=decrease:flags=lanczos'
    # A separate opaque copy panel masks the overflow of a deliberate macro.
    panel=''
    if crop:
        on_dark = bool(reverse or scene)
        ink = dark if on_dark else paper
        px = pane if reverse else 0
        panel = f',drawbox=x={px}:y=0:w={1280-pane}:h=720:color=0x{ink}:t=fill'
    return bg,scale,x,y,reverse,on_dark,panel


def compose_landscape(ffmpeg,folder,p,model,trends,*,campaign,previous=None,style=None):
    """Produce a separate silent YouTube master directly from local product assets.

    The optional opener belongs to the vertical cuts. No portrait opener or
    rendered short is used as input to the landscape storyboard.
    """
    folder=Path(folder).resolve()
    if not campaign or campaign.get('method') not in ('problem','scene','demo'):
        raise ValueError('横版制作需要有效的营销文件。')
    if style is not None and style not in STYLES:
        raise ValueError('未知的短片创意。')
    if p.get('motion'):
        if __package__:
            from . import motion
        else:
            import motion
        return motion.compose(ffmpeg,folder,p,'YouTube',campaign=campaign,previous=previous)
    photos={pic['file']:pic for pic in p['images']}
    model=bool(model and all((folder/(SEQUENCE%i)).is_file() for i in range(1,25)))
    shots=_wide_plan(p,model,campaign,previous)
    if not 2<=len(shots)<=20:
        raise RuntimeError('横版分镜清单不完整。')
    dark,paper,accent=palette(p)
    if p.get('modelType')=='jetfan':
        dark,paper,accent='17212C','F3F4F5','FF742E'
    inputs,filters=[],[]
    titles=backdrop=WIDE_BASE
    appearances={}
    cursor=0
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        wd=Path(tmp)
        for i,shot in enumerate(shots):
            start,stop=shot['start'],shot['end']
            n=round(stop*FPS)-cursor
            if abs(start*FPS-cursor)>.001 or n<=0 or stop>120:
                raise RuntimeError('横版分镜时间异常。')
            source=shot['source']
            item=photos.get(source)
            if source==SEQUENCE and model:
                if n!=48 or any((folder/(SEQUENCE%j)).resolve()!=folder/(SEQUENCE%j) for j in range(1,25)):
                    raise RuntimeError('转台帧路径或时长异常。')
                inputs+=['-threads','1','-framerate','12','-start_number','1','-i',str(folder/SEQUENCE)]
                backdrop+=_wide_orbit(start,stop,accent)
            elif item and re.fullmatch(r'images/[A-Za-z0-9][A-Za-z0-9_.-]{0,126}\.(?:png|jpe?g|webp)',source,re.I):
                path=folder/source
                if not path.is_file() or path.resolve()!=path:
                    raise RuntimeError('横版缺少本地商品图片。')
                if source not in appearances:
                    appearances[source]=inspect(ffmpeg,path)
                item={**item,**appearances[source]}
                inputs+=['-threads','1','-i',str(path)]
            else:
                raise RuntimeError('横版分镜仅能使用本项目的商品图或转台。')
            bg,scale,x,y,reverse,on_dark,panel=_wide_stage(p,shot,item,i,len(shots),n,dark,paper)
            titles+=_wide_copy(start,stop,p,shot,i,len(shots),reverse,on_dark,accent)
            filters.append(f'[{i}:v]{scale},format=rgba,setsar=1[v{i}]')
            base=f'color=c=0x{bg}:s=1280x720:r={FPS}:d={(n+1)/FPS},format=rgba'
            if item is None:
                base+=f',setpts=PTS+{start}/TB,ass=wall.ass,setpts=PTS-STARTPTS'
            filters.append(base+f'[base{i}]')
            filters.append(f"[base{i}][v{i}]overlay=x='{x}':y='{y}':format=auto{panel},"
                           f'format=yuv420p,trim=end_frame={n},setpts=PTS-STARTPTS[o{i}]')
            cursor+=n
        (wd/'wall.ass').write_text(backdrop,encoding='utf-8')
        (wd/'titles.ass').write_text(titles,encoding='utf-8')
        filters.append(''.join(f'[o{i}]' for i in range(len(shots)))+
                       f'concat=n={len(shots)}:v=1:a=0,ass=titles.ass,setsar=1,format=yuv420p[master]')
        movie=wd/'YouTube.mp4'
        ff(ffmpeg,['-filter_complex_threads','3',*inputs,'-filter_complex',';'.join(filters),
            '-map','[master]','-an','-frames:v',str(cursor),'-c:v','libx264','-threads','3',
            '-crf','17','-preset','veryfast','-movflags','+faststart',str(movie)],wd)
        ff(ffmpeg,['-xerror','-threads','2','-i',str(movie),'-f','null','-'],wd)
        samples='+'.join('eq(n\\,%d)'%int((s['start']+s['end'])*FPS/2) for s in shots)
        cols=3 if len(shots)%3==0 else 2
        tile=f'{cols}x{math.ceil(len(shots)/cols)}'
        ff(ffmpeg,['-filter_threads','2','-threads','1','-i',str(movie),'-vf',
                   f'select={samples},scale=384:216,tile={tile}','-frames:v','1','-q:v','2',
                   str(wd/'YouTube-check.jpg')],wd)
        (wd/'YouTube-shots.json').write_text(json.dumps(shots,indent=2,ensure_ascii=False),encoding='utf-8')
        for name in ('YouTube-shots.json','YouTube-check.jpg','YouTube.mp4'):
            (wd/name).replace(folder/name)
    return 'YouTube.mp4'
