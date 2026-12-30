"""Continuous, silent scene cuts. Normalize only the selected segment of each source.

Inputs are local MP4/MOV/WebM, or the explicitly requested 3D concept demo.
The portrait and landscape layouts render independently from the same clean extracts.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from . import reels, local_assets
else:
    import reels, local_assets

FPS = reels.FPS
VIDEO = re.compile(r'motion/[0-9a-f]{20}\.mp4')
MAX_BYTES = 96 * 1024 * 1024
SIMULATION = {
    'en': ('SIMULATED DEMO', '3D CONCEPT  /  SIMULATED AIRFLOW'),
    'es': ('DEMOSTRACIÓN SIMULADA', 'CONCEPTO 3D  /  AIRE SIMULADO'),
    'de': ('SIMULATION', '3D-KONZEPT  /  SIMULIERTER LUFTSTROM'),
}


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as handle:
        for buf in iter(lambda:handle.read(1024*1024), b''):
            h.update(buf)
    return h.hexdigest()


def validate(items):
    if not isinstance(items,list) or not 1<=len(items)<=3:
        raise ValueError('请提供一至三段同款使用视频。')
    for entry in items:
        if (not isinstance(entry,dict) or not isinstance(entry.get('file'),str)
                or not VIDEO.fullmatch(entry['file'])
                or not isinstance(entry.get('sha256'),str)
                or not re.fullmatch('[0-9a-f]{64}',entry['sha256'])
                or entry['file']!='motion/'+entry['sha256'][:20]+'.mp4'
                or not isinstance(entry.get('frames'),int) or not FPS<=entry['frames']<=15*FPS
                or any(type(entry.get(k))!=int or not 240<=entry[k]<=1600 for k in ('width','height'))):
            raise ValueError('使用视频的信息或文件路径无效。')
    return items


def checked(folder,item):
    path = folder/item['file']
    if (path.is_symlink() or path.resolve()!=path or not path.is_file()
            or not 0<path.stat().st_size<=MAX_BYTES or digest(path)!=item['sha256']):
        raise ValueError('场景视频丢失或与素材清单不一致，请核对原项目。')
    return path


def _scan(ff,src):
    # Measure the decoded frame count, not untrusted container duration. Reject
    # frozen media before adding any animated graphics that would mask it.
    cmd=[str(ff),'-v','info','-nostdin','-xerror','-filter_threads','1','-threads','2',
         '-protocol_whitelist','file','-max_pixels','32000000','-f','mov','-i',str(src),
         '-map','0:V:0','-an','-sn','-dn','-vf','scale=48:48:flags=area,format=gray',
         '-frames:v',str(FPS*15+1),'-fps_mode','passthrough','-f','rawvideo','-']
    proc=subprocess.run(cmd,capture_output=True,check=True,timeout=90)
    data=proc.stdout
    # Inspect the normalized track, after applying rotation and pixel aspect ratio.
    info=proc.stderr.decode('utf-8','ignore').partition('Output #0')[0]
    size_info=re.search(r'Video: [^\n]*?, (\d{2,5})x(\d{2,5})(?:[ ,\[]|$)',info)
    if not size_info:
        raise ValueError('未识别到可用的视频画幅。')
    width,height=map(int,size_info.groups())
    if min(width,height)<240 or max(width,height)>4*min(width,height):
        raise ValueError('视频短边至少 240 像素，宽高比不得超过 4∶1。')
    size=48*48
    frames=len(data)//size
    if not FPS<=frames<=FPS*15 or len(data)%size:
        raise ValueError('选中的画面不足 1 秒，或超过 15 秒，请检查视频起点和时长。')
    prev=data[:size]
    changes=0
    for offset in range(4*size,len(data),4*size):
        now=data[offset:offset+size]
        if sum(abs(a-b)>4 for a,b in zip(now,prev))>=8:
            changes+=1
            if changes>=3:
                break
        else:
            changes=0
        prev=now
    if changes<3:
        raise ValueError('片段中没有检测到足够的画面变化，请选取能看到产品使用动作的视频。')
    return frames,width,height


def extract(ff,folder,spec):
    """Transcode from an explicit start. Never copy original metadata, audio or paths."""
    items=[]
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage=Path(tmp)/'motion'
        stage.mkdir()
        for n,(src,role) in enumerate(spec['videos'],1):
            start,duration=spec.get('ranges',{}).get(n,(0,8))
            out=Path(tmp)/f'part-{n}.mp4'
            demuxer=local_assets.VIDEOS[src.suffix.lower()]
            vf=("setpts=PTS-STARTPTS,fps=24,scale='min(1600,iw)':'min(1600,ih)'"
                ":force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos:reset_sar=1,format=yuv420p")
            cmd=[str(ff),'-nostdin','-loglevel','error','-xerror','-threads','2','-filter_threads','1',
                 '-protocol_whitelist','file','-max_pixels','32000000','-ss',f'{start:.3f}',
                 '-f',demuxer,'-i',str(src),'-map','0:V:0','-map_metadata','-1','-map_chapters','-1',
                 '-an','-sn','-dn','-vf',vf,'-frames:v',str(round(duration*FPS)),
                 '-threads','2','-c:v','libx264','-crf','16','-preset','veryfast',
                 '-maxrate','25M','-bufsize','40M','-movflags','+faststart',str(out)]
            try:
                subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=120,check=True)
                frames,width,height=_scan(ff,out)
                if spec.get('framing')=='keyboard' and (frames,width,height)!=(144,960,540):
                    raise ValueError('键盘跟拍仅适用于完整的 960×540、6 秒样机动画，请去掉 framing 或改用原片。')
                if not 0<out.stat().st_size<=MAX_BYTES:
                    raise ValueError('片段文件过大，请缩短时长。')
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                why=str(exc) if isinstance(exc,ValueError) else '未能解码所选片段，请核对起点和格式。'
                raise ValueError(f'视频 {n} 未能剪入。'+why) from exc
            sha=digest(out)
            name=sha[:20]+'.mp4'
            out.replace(stage/name)
            items.append(dict(file='motion/'+name,sha256=sha,frames=frames,sourceIndex=n,
                              sourceStart=start,role=role,width=width,height=height))
        validate(items)
        stage.rename(folder/'motion')
    return items


def plan(product,campaign,wide,previous=None):
    """Subtitles can change without interrupting or looping the filmed action."""
    clips=validate(product['motion'])
    total=sum(i['frames'] for i in clips)
    title=product['name']
    brief=campaign or dict(method='scene',hook=title,headline=title,cta='Which detail would you like to see?')
    if previous is not None:
        # Revisions are limited to copy and schedule, never arbitrary time or source redirects.
        if len(previous)!=len(clips)+1 or round(previous[-1]['end']*FPS)!=total:
            raise ValueError('分镜与原视频时长不一致。')
        brief={**brief,'hook':previous[0]['headline'],'cta':previous[-1]['headline'],
               'language':previous[0].get('language',brief.get('language','en')),
               'headline':previous[0].get('feature',''),'method':previous[0].get('method','scene')}
    rows=[]
    cursor=0
    for i,clip in enumerate(clips):
        last=i==len(clips)-1
        n=clip['frames']
        split=n-min(round(2.4*FPS),n//2) if last else n
        for at,end in ([(0,split),(split,n)] if last else [(0,n)]):
            headline=brief['cta'] if at else brief['hook'] if i==0 else brief['headline']
            row=dict(source=clip['file'],sourceFrame=at,start=(cursor+at)/FPS,end=(cursor+end)/FPS,
                     headline=headline,shot='',role='scene',method=brief['method'],
                     layout='landscape' if wide else 'portrait',continuous=True)
            if not rows:
                row.update(hook=headline,feature=brief['headline'],language=brief.get('language','en'))
            if at: row.update(cta=headline)
            if previous is not None:
                orig=previous[len(rows)]
                if (orig['source']!=row['source'] or orig['start']!=row['start']
                        or orig['end']!=row['end'] or orig.get('sourceFrame')!=at):
                    raise ValueError('原分镜引用的场景片段不一致。')
            rows.append(row)
        cursor+=n
    return rows


def _keyboard(p):
    # Only the authored 3D path has known product bounds. Merchant footage is
    # always fit in its entirety unless this simulation preset is requested.
    clips=p['motion']
    preset=(p.get('framing')=='keyboard' and p.get('simulation') is True)
    concept=p.get('concept') is True and p.get('modelType')=='jetfan'
    return ((preset or concept)
            and len(clips)==1 and clips[0]['width']==960 and clips[0]['height']==540
            and clips[0]['frames']==144)


def _titles(p,rows,wide):
    """Typeset outside the full frame of the source video, including callouts."""
    start=0
    end=rows[-1]['end']
    ink='F6F7F7'
    tall=portrait_source(p)
    is_simulation=p.get('concept') or p.get('simulation')
    keyboard=_keyboard(p)
    caption=SIMULATION.get(rows[0].get('language'),SIMULATION['en'])[1 if p.get('concept') or keyboard else 0]
    accent='FFA361' if is_simulation or 'orange' in p.get('color','').lower() else '7CE7DA'
    out=[reels.WIDE_BASE if wide else reels.BASE]
    def bar(x,y,w,h,c):
        out.append(reels.line(0,end,rf'\pos({x},{y})\p1'+reels.color(c),reels.rect(w,h),1))
    def text(value,x,y,width,height,maximum,*,tone=ink,bold=True,center=False,move=False):
        value=reels.clean(value,120)
        size,lines=reels._wide_wrap(value,width,height,maximum)
        if center:y-=len(lines)*size//2
        for j,s in enumerate(lines):
            top=y+j*size
            place=rf'\move({x},{top+8},{x},{top},0,180)' if move else rf'\pos({x},{top})'
            face='Hiragino Sans' if re.search('[\u3000-\u9fff]',s) else 'Helvetica Neue'
            tags=place+rf'\fn{face}\fs{size}\b{700 if bold else 400}'+reels.color(tone)
            out.append(reels.line(start,end,tags,s,3))
    # Stable margins for the shorts player controls, channel name and description.
    name=p['name'].upper()
    if wide:
        bar(44,70,48,5,accent)
        text(name,44,93,290,95,23)
        if is_simulation:
            text(caption,44,604,300,60,21,tone=accent)
    else:
        bar(44,65,42,5,accent)
        text(name,44,82,566,50,21)
        if is_simulation:
            text(caption,44,1100,550,46,20,tone=accent)
    for row in rows:
        start,end=row['start'],row['end']
        if wide:
            text(row['headline'],44,363,294,310,54,center=True,move=True)
            if not is_simulation and row['headline']!=rows[0]['feature']:
                text(rows[0]['feature'],44,572,290,87,22,tone=accent)
        else:
            text(row['headline'],44,199 if tall else 231 if keyboard else 261,584,120 if tall else 186,
                 53 if tall else 66,center=True,move=True)
            if not tall and row['headline']!=rows[0]['feature']:
                text(rows[0]['feature'],44,1036 if keyboard else 1007,562,95,35,tone='D5DEE7',center=True)
    return ''.join(out)


def portrait_source(p):
    return any(c['height']>=c['width'] for c in p['motion'])


def _layout(idx,wide,tall,keyboard=False):
    # The keyboard preset follows the known 3D flight path in the portrait cut.
    # A soft background fills the rest of the canvas without covering the action.
    w,h=(1280,720) if wide else (720,1280)
    box=(912,696) if wide else (720,800 if tall else 552)
    x='356+(912-w)/2' if wide else '(W-w)/2'
    y='(H-h)/2' if wide else '280+(800-h)/2' if tall else '388+(552-h)/2'
    framing=''
    if keyboard and not wide:
        box=(720,624)
        y='346+(624-h)/2'
        framing="crop=624:540:'200+34*cos(2*PI*(t+0.4)/6)':0,"
    return (f'[{idx}:v]setpts=PTS-STARTPTS,setsar=1,split=2[base{idx}][scene{idx}];'
            f'[base{idx}]scale={w//4}:{h//4}:force_original_aspect_ratio=increase,'
            f'crop={w//4}:{h//4},gblur=sigma=19,scale={w}:{h},setsar=1,'
            f'drawbox=color=0x0C1728@0.84:t=fill[paper{idx}];'
            f'[scene{idx}]{framing}scale={box[0]}:{box[1]}:force_original_aspect_ratio=decrease:'
            f'force_divisible_by=2:flags=lanczos,setsar=1[video{idx}];'
            f'[paper{idx}][video{idx}]overlay=x={x}:y={y}:shortest=1,setsar=1[o{idx}]')


def compose(ff,folder,p,output,*,campaign=None,previous=None):
    wide=output=='YouTube'
    rows=plan(p,campaign,wide,previous)
    clips=p['motion']
    frames=sum(i['frames'] for i in clips)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        wd=Path(tmp)
        args=['-filter_complex_threads','3']
        filters=[]
        for i,item in enumerate(clips):
            path=checked(folder,item)
            args.extend(['-protocol_whitelist','file','-max_pixels','32000000','-threads','2',
                         '-f','mov','-i',str(path)])
            filters.append(_layout(i,wide,portrait_source(p),_keyboard(p)))
        (wd/'captions.ass').write_text(_titles(p,rows,wide),encoding='utf8')
        filters.append(''.join(f'[o{i}]' for i in range(len(clips)))+
                       f'concat=n={len(clips)}:v=1:a=0,ass=captions.ass,format=yuv420p[master]')
        movie=wd/(output+'.mp4')
        reels.ff(ff,[*args,'-filter_complex',';'.join(filters),'-map','[master]','-an',
                     '-map_metadata','-1','-map_chapters','-1','-frames:v',str(frames),'-r','24',
                     '-c:v','libx264','-threads','3','-crf','17','-preset','veryfast','-movflags','+faststart',
                     str(movie)],wd)
        # Decode every encoded frame, including the end of the last input. A
        # truncated timeline must never produce an apparently successful edit.
        decoded=subprocess.run([str(ff),'-nostdin','-loglevel','error','-xerror','-threads','2',
            '-filter_threads','1','-i',str(movie),'-map','0:V:0','-an','-vf','scale=2:2,format=gray',
            '-frames:v',str(frames+1),'-fps_mode','passthrough','-f','rawvideo','-'],
            capture_output=True,check=True,timeout=180)
        if len(decoded.stdout)!=4*frames:
            raise RuntimeError('成片时长与所选视频不一致，请核对分段。')
        points='+'.join('eq(n\\,%d)'%round((frames-1)*n/5) for n in range(6))
        size,tile=('384:216','2x3') if wide else ('216:384','3x2')
        reels.ff(ff,['-filter_threads','1','-threads','1','-i',str(movie),'-vf',
                     f'select={points},scale={size},tile={tile}','-frames:v','1','-q:v','2',
                     str(wd/(output+'-check.jpg'))],wd)
        (wd/(output+'-shots.json')).write_text(json.dumps(rows,indent=2,ensure_ascii=False),encoding='utf8')
        for suffix in ('-shots.json','-check.jpg','.mp4'):
            (wd/(output+suffix)).replace(folder/(output+suffix))
    return output+'.mp4'
