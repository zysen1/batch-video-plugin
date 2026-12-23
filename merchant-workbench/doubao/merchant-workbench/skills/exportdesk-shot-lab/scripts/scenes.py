"""Composite four short ads from transparent Blender views and still backplates."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import wave

try:
    import numpy as np
except ImportError:
    raise SystemExit('当前 Python 缺少 NumPy，请在建模环境中运行或安装 numpy。')

FPS, DURATION = 24, 6
SCENES = ('dive','drift','splash','camp')
F = np.float32


def executable():
    ff = os.environ.get('IMAGEIO_FFMPEG_EXE') or shutil.which('ffmpeg')
    if not ff:
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
            ff = get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise ValueError('请先安装 FFmpeg 或 imageio-ffmpeg。')
    return ff


def run(ff, *args):
    return subprocess.run([ff,'-nostdin','-v','error','-threads','2',*map(str,args)],
                          check=True,stdout=subprocess.PIPE,timeout=90).stdout


def local(s):
    if '://' in s or s.startswith(('//','\\\\')) or '\n' in s:
        raise ValueError('请使用本地目录。')
    return Path(s).expanduser().absolute()


def load_turn(ff, folder, tmp, size):
    if not folder.is_dir():
        raise ValueError('请指定 Blender 输出的 frames 目录。')
    paths = sorted([p for p in folder.glob('*.png') if p.is_file() and not p.is_symlink()
                    and re.fullmatch(r'[\w-]*\d+\.png',p.name)],
                   key=lambda p:int(re.search(r'(\d+)\.png$',p.name)[1]))
    if not 8<=len(paths)<=360:
        raise ValueError('需要 8 至 360 张按顺序编号的透明 PNG 旋转帧。')
    recipe = folder.parent/'recipe.json'
    roll = 0.
    if recipe.is_file() and not recipe.is_symlink() and recipe.stat().st_size<65536:
        roll = float(json.loads(recipe.read_text(encoding='utf8')).get('roll',0))
    if not -45<=roll<=45:
        raise ValueError('倾角超出范围。')
    # Bound peak memory and keep the first, front-facing view.
    pick = np.linspace(0,len(paths),min(64,len(paths)),endpoint=False).astype(int)
    for i,index in enumerate(pick):
        src = paths[index]
        with src.open('rb') as f:
            hdr = f.read(24)
        if (not hdr.startswith(b'\x89PNG\r\n\x1a\n') or src.stat().st_size>48*1024**2
                or max(int.from_bytes(hdr[i:i+4],'big') for i in (16,20))>8192):
            raise ValueError(f'无法使用旋转帧 {src.name}')
        shutil.copyfile(src,tmp/f'spin{i:04}.png')
    side = min(960,max(384,size))
    chain = (f'scale={side}:{side}:force_original_aspect_ratio=decrease:flags=lanczos,'
             f'format=rgba,pad={side}:{side}:(ow-iw)/2:(oh-ih)/2:color=black@0,'
             f'rotate={-math.radians(roll):.8f}:fillcolor=black@0:bilinear=1,format=rgba')
    buf = run(ff,'-protocol_whitelist','file','-f','image2','-i',tmp/'spin%04d.png','-vf',chain,
              '-c:v','rawvideo','-pix_fmt','rgba','-f','rawvideo','-')
    if len(buf)!=len(pick)*side*side*4:
        raise ValueError('旋转序列有损坏帧。')
    stack = np.frombuffer(buf,np.uint8).reshape(len(pick),side,side,4)
    views=[]
    for frame in stack:
        alpha=frame[...,3]
        ys,xs=np.nonzero(alpha>90)
        if not len(ys) or np.count_nonzero(alpha<8)<side*side*.04:
            raise ValueError('请使用带透明背景的 Blender 渲染序列。')
        box = frame[max(ys.min()-2,0):ys.max()+3,max(xs.min()-2,0):xs.max()+3].copy()
        views.append(box)
    return views


def smooth(t,a,b):
    u=min(1.,max(0.,(t-a)/(b-a)))
    return u*u*(3-2*u)


def crop_plate(ff, path, w, h):
    """Still photograph. Portrait framing retains the sides via a defocused extension."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'缺少场景背景 {path.name}')
    def image(vf):
        buf=run(ff,'-protocol_whitelist','file','-f','jpeg_pipe','-i',path,'-vf',vf,
                '-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-')
        return np.frombuffer(buf,np.uint8).reshape(h,w,3)
    blur=image(f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},gblur=sigma={w*.033:.3f}')
    if w>=h:
        sharp=image(f'scale={w}:{h}')
    else:
        sh=round(w*(.8 if path.stem=='drift' else 1.1)/2)*2
        region=(f'scale={w}:{sh}:force_original_aspect_ratio=increase,crop={w}:{sh},'
                f'pad={w}:{h}:0:({h}-{sh})/2:black')
        sharp=image(region)
        top=(h-sh)//2
        extension=image(region+f',fillborders=top={top+3}:bottom={top+3}:mode=smear,'
                        f'gblur=sigma={w*.071:.3f}')
        weight=np.clip((sh/2-np.abs(np.arange(h,dtype=F)-h/2))/(sh*.128),0,1)
        weight=(weight**2*(3-2*weight))[:,None,None]
        sharp=sharp*weight+extension*(1-weight)
    return sharp.astype(F),blur.astype(F)


def grid(w,h):
    return np.arange(w,dtype=F)[None,:],np.arange(h,dtype=F)[:,None]


def mix(pic,col,amount):
    m=np.asarray(amount,dtype=F)
    if m.ndim==2:
        m=m[...,None]
    pic*=1-m
    pic+=np.asarray(col,dtype=F)*m


def scale_rgba(img,w,h,x0,y0,x1,y1):
    """Separable bilinear sampling. Work on the visible part, including macro shots."""
    def sample(a,b,total,n):
        q=np.clip((np.arange(a,b,dtype=F)+.5)*n/total-.5,0,n-1.001)
        return q.astype(np.int32),(q-np.floor(q))
    iy,fy=sample(y0,y1,h,len(img))
    ix,fx=sample(x0,x1,w,img.shape[1])
    fy=fy[:,None,None]
    fx=fx[None,:,None]
    vertical=img[iy]*(1.-fy)+img[iy+1]*fy
    return vertical[:,ix]*(1.-fx)+vertical[:,ix+1]*fx


def put(pic,view,x,bottom,height,light):
    h,w=pic.shape[:2]
    ph=max(3,round(height))
    pw=max(3,round(view.shape[1]*ph/view.shape[0]))
    px,py=round(x-pw/2),round(bottom-ph)
    left,right,top,base=max(0,px),min(w,px+pw),max(py,0),min(h,py+ph)
    if right<=left or base<=top:
        return
    plane=scale_rgba(view,pw,ph,left-px,top-py,right-px,base-py)
    alpha=plane[:,:,3:4]*(1/255)
    area=pic[top:base,left:right]
    area*=1-alpha
    area+=plane[:,:,:3]*alpha*np.array(light,dtype=F)


def platform(scene,w,h,y,rng):
    """Perspective foreground, surface grain and an elliptical contact shadow."""
    if scene=='dive':
        return None
    x,v=grid(w,h-y)
    z=v/(h-y)
    edge=((x/w-.5)**2)
    variation=rng.normal(0,.012,(h-y,w)).astype(F)
    if scene=='camp':
        grain=np.sin(v*.8+1.9*np.sin(x*.021+v*.3)+np.sin(v*1.6))*0.10
        grain+=np.sin(v*.1+np.sin(x*.012))*.13
        intensity=.39+grain+variation*1.9+.68*np.exp(-((x/w-.42)**2+.7*z*z)/.14)
        intensity[(v[:,0]%(max(24,h//12)))<2]*=.18
        color=(139,80,41)
    elif scene=='drift':
        intensity=1.02-.32*z-.22*edge+variation*2
        color=(221,135,70)
    else:
        intensity=1.04-.23*z-.2*edge+variation*.3
        color=(207,239,246)
    table=intensity[...,None]*np.array(color,dtype=F)
    table[0:max(1,h//430)]*=1.34
    shadow=np.exp(-(((x-w/2)/(.18*min(w,h)))**2 + ((v-.052*h)/(.017*h))**2))
    shadow+=.5*np.exp(-(((x-w/2)/(.115*min(w,h)))**2 + ((v-.052*h)/(.006*h))**2))
    return table,shadow


def arc(scene,t):
    """Return horizontal centre, lower edge, height, yaw in turns and surface contact."""
    if scene=='dive':
        s=max(t-.87,0)
        rise=min(1,s/.96)
        y=1.64-1.01*(2*rise-rise*rise)
        settle=max(0,s-.96)
        y+=.155*(1.-math.cos(settle*4.7)*math.exp(-2.1*settle))
        x=.5-.22*math.cos(3.7*s)*math.exp(-1.24*s)
        height=.29+.30*smooth(t,.93,1.98)+.046*smooth(t,2.9,5.7)
        return x,y,height,smooth(t,.82,3.95),0
    if scene=='drift':
        f=min(1,max(0,(t-1.12)/1.76))
        x=.5-.75*(1-f)**2.05
        y=.92-.12*f-1.24*f*(1-f)
        if t>2.88:
            s=t-2.88
            y-=.046*abs(math.sin(s*12))*math.exp(-s*4)
        return x,y,.28+.296*smooth(t,1.16,2.77)+.035*smooth(t,3,5),smooth(t,1,3.85),smooth(t,2.3,2.96)
    if scene=='splash':
        z=smooth(t,1.85,3.85)
        height=1.19-.56*z
        y=1.27-.47*z
        return .52-.02*z,y,height,smooth(t,.94,3.89),z
    s=smooth(t,1.03,2.54)
    return .86-.36*s,.72+.08*s,.36+.242*s+.01*smooth(t,3.8,5.75),.73+.27*smooth(t,1.13,3.9),s


def soft_disc(pic,px,py,radius,color,opacity,mode='dust'):
    h,w=pic.shape[:2]
    r=max(1,int(radius))
    x0,x1=max(0,int(px)-r),min(w,int(px)+r+1)
    y0,y1=max(0,int(py)-r),min(h,int(py)+r+1)
    if x0>=x1 or y0>=y1:
        return
    x,y=grid(x1-x0,y1-y0)
    x=(x+x0-px)/r
    y=(y+y0-py)/r
    d=x*x+y*y
    part=pic[y0:y1,x0:x1]
    if mode=='water':
        mask=np.clip((1-d)*8,0,1)
        caustic=.35+.44*y+.1*x+.88*np.exp(-40*((x+.32)**2+(y+.48)**2))
        edge=np.clip((d-.54)*2.1,0,1)
        mix(part,(27,103,137),mask*opacity*(.36+edge*.45))
        mix(part,(245,255,255),np.clip(caustic+edge*.3,0,1)*mask*opacity)
    else:
        alpha=np.maximum(1.-d,0)
        mix(part,color,alpha*alpha*opacity)


def particles(pic,scene,t,items,front):
    h,w=pic.shape[:2]
    side=min(w,h)
    if scene=='dive':
        return
    for i,(a,b,c,d,e) in enumerate(items):
        if (i%3==0)!=front:
            continue
        if scene=='drift':
            s=t-1.02-.48*e
            if not 0<s<3.3:
                continue
            fade=smooth(s,0,.22)*(1-smooth(s,1.04,3.2))
            x=-.15+a*.8+s*(.27+.28*d)
            y=.73+.12*b-s*(.04+.27*c)+.035*s*s
            r=side*(.042+.16*s)*(.55+d) if i<34 else side*(.001+.006*d)
            soft_disc(pic,x*w,y*h,r,(241,168+42*b,93),fade*(.34 if i<34 else .91))
        elif scene=='splash':
            s=t-.98
            if s<0:
                continue
            # Burst, a brief high-speed-camera hold, then fall under gravity.
            u=.76*(1-math.exp(-3*s))+.27*max(s-2.3,0)
            x=.5+(a-.5)*u*1.67
            y=.76-(.59+.7*b)*u+.54*u*u+.12*max(0,s-2.7)**2
            r=side*(.003+.02*c*c)*(1.3 if front else .7)
            if y<.742 and (not front or abs(x-.5)>.135):
                soft_disc(pic,x*w,y*h,r,(242,255,255),.94*smooth(s,0,.25),'water')
        elif scene=='camp':
            life=(e+t*(.23+a*.25))%1
            x=.76+.15*(a-.5)+.05*math.sin(6*life+d*8)+life*(b-.62)*.38
            y=.71-.62*life
            r=side*(.003+.009*d*d)*(1.35 if front else .8)
            opacity=.9*math.sin(math.pi*life)*smooth(t,.4,1.6)
            soft_disc(pic,x*w,y*h,r,(255,156+80*c,56),opacity)


def rope(pic,t):
    if not .22<t<2.4:
        return
    h,w=pic.shape[:2]
    x=np.arange(w,dtype=F)
    pull=smooth(t,.27,.99)
    recoil=smooth(t,.99,1.87)
    centre=h*(1.07-.36*pull+.72*recoil)-x*.28
    centre+=h*.068*np.sin(1.4*math.pi*x/w+t*7)*(1-pull+recoil)
    radius=int(min(w,h)*(.018+.008*pull))
    offsets=np.arange(-radius,radius+1)[:,None]
    yy=np.rint(centre).astype(int)+offsets
    xx=np.broadcast_to(x.astype(int),yy.shape)
    valid=(yy>=0)&(yy<h)
    ridge=offsets/radius
    lum=22.+38*(1-ridge*ridge)+9*np.sin((xx+offsets*.72+t*w*.27)*.93)
    lum+=40*np.exp(-((ridge+.63)*6)**2)
    pic[yy[valid],xx[valid]]=lum[valid,None]*np.array([.86,.93,1.02],F)


def sound(scene,output):
    """Locally synthesised cue with wind, gravel, bubbles or fire transients."""
    fs=44100
    t=np.arange(fs*DURATION,dtype=F)/fs
    rng=np.random.default_rng(244)
    def noise(taps):
        return np.convolve(rng.normal(size=len(t)).astype(F),np.ones(taps,F)/np.sqrt(taps),mode='same')
    def puff(centre,width):
        return np.exp(-((t-centre)/width)**2)
    def hit(at,f0,decay,sweep=0):
        u=np.maximum(0.,t-at)
        return np.sin(math.tau*(f0*u+.5*sweep*u*u))*np.exp(-decay*u)*np.minimum(1,u*210)
    if scene=='dive':
        cue=noise(62)*(.043*puff(.69,.29)+.077*puff(1.43,.28))
        cue+=.23*hit(1.04,92,4,173)+.15*hit(1.09,46,3,22)
    elif scene=='drift':
        cue=.12*np.sin(math.tau*(66*t+32*t*t))*puff(.89,.46)
        cue+=noise(28)*(.08*puff(1.11,.32)+.031*puff(2.84,.17))
        cue+=.4*hit(2.87,73,8,-40)
    elif scene=='splash':
        cue=.062*noise(11)*puff(1.15,.29)
        for i in range(34):
            cue+=.054*hit(.86+rng.random()**2*1.53,rng.uniform(340,1560),32,4700)
    else:
        cue=noise(87)*.016+.043*noise(19)*puff(1.17,.32)
        for i in range(42):
            cue+=.047*hit(rng.random()*5.9,rng.uniform(330,2100),182)
    for i,note in enumerate((147,220,294,370,440,554,659)):
        cue+=.077*hit(.95+i*.42,note,1.34)
        cue+=.042*hit(3.83+i*.082,note,.99)
    cue*=np.minimum(1,t*8)*np.clip((DURATION-t)*2,0,1)
    with wave.open(str(output),'wb') as audio:
        audio.setparams((1,2,fs,0,'NONE','NONE'))
        audio.writeframes((np.clip(cue,-.96,.96)*32000).astype('<i2').tobytes())


def render(ff,views,art,scene,tmp,w,h):
    sharp,blur=crop_plate(ff,art/(scene+'.jpg'),w,h)
    rng=np.random.default_rng(622)
    x,y=grid(w,h)
    side=min(w,h)
    yt=round(h*.748)
    table=platform(scene,w,h,yt,rng)
    items=rng.uniform(size=({'drift':147,'camp':44,'splash':74,'dive':0}[scene],5))
    fog=1.-np.clip(.38*((x/w-.5)**2+(y/h-.48)**2),0,.35)
    focused=blur.copy()
    if scene=='camp':
        focused=focused*np.array([.82,.79,.89],F)
    elif scene=='dive':
        focused=focused*np.array([.77,.84,.83],F)
    elif scene=='splash':
        focused=focused*.85+np.array([29,37,43],F)
    sharp*=fog[...,None]
    focused*=fog[...,None]
    sound_path=tmp/(scene+'.wav')
    movie=tmp/(scene+'.mp4')
    sound(scene,sound_path)
    args=[ff,'-nostdin','-v','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{w}x{h}',
          '-framerate',str(FPS),'-i','pipe:0','-i',str(sound_path),'-map','0:v','-map','1:a',
          '-vf','scale=out_range=tv:out_color_matrix=bt709,format=yuv420p','-colorspace','bt709',
          '-color_range','tv','-c:v','libx264','-crf','17','-preset','veryfast','-threads','2',
          '-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-movflags','+faststart',str(movie)]
    with subprocess.Popen(args,stdin=subprocess.PIPE) as encoder:
        for n in range(FPS*DURATION):
            t=n/FPS
            transition=smooth(t,.86,1.29)
            if transition<=0:
                pic=sharp.copy()
            elif transition>=1:
                pic=focused.copy()
            else:
                pic=sharp*(1-transition)+focused*transition
            cx,bottom,height,yaw,contact=arc(scene,t)
            if table is not None and transition:
                surf,shadow=table
                if transition==1:
                    pic[yt:]=surf
                else:
                    mix(pic[yt:],surf,transition)
                pic[yt:]*=1.-shadow[...,None]*F(.49*contact)
            particles(pic,scene,t,items,False)
            if scene=='camp':
                flicker=.84+.084*math.sin(13*t)+.055*math.sin(9*t)
                soft_disc(pic,.74*w,.62*h,.37*side,(255,134,34),flicker*.39)
                soft_disc(pic,.45*w,.71*h,.24*side,(255,159,65),.24*flicker)
            index=round(yaw*len(views))%len(views)
            view=views[index]
            # Keep wide packaging inside portrait safe margins after the macro reveal.
            max_h=.87*w*view.shape[0]/view.shape[1]
            actual_h=height*h if scene=='splash' and t<1.85 else min(height*h,max_h)
            if t>=1.08:
                light={'camp':(1.02,.90,.78),'dive':(.95,1,1.02),'splash':(.96,1,1.04),'drift':(1.03,.96,.9)}
                put(pic,view,cx*w,bottom*h,actual_h,light[scene])
            particles(pic,scene,t,items,True)
            if scene=='dive':
                rope(pic,t)
                if .85<t<1.34:
                    mix(pic,(186,251,242),.15*math.exp(-((t-1.08)/.106)**2))
            elif scene=='drift' and .54<t<1.67:
                # A close foreground tire wipes the lens before the product clears the dust.
                phase=(t-1.1)/.48
                radius=math.hypot(w,h)*.63
                dx=(x-w*.5-phase*(radius+w*.85))
                dy=y-h*.5
                rr=(dx*dx+dy*dy)/(radius*radius)
                alpha=np.clip((1-rr)*24,0,1)
                ring=4.+9.*rr+7.*np.sin(rr*75+t*41)+12.*np.exp(-((rr-.78)*26)**2)
                mix(pic,ring[...,None]*np.array([1.,.82,.68],F),alpha)
            elif scene=='splash' and .67<t<1.7:
                flare=math.exp(-((t-1.088)/.169)**2)
                mix(pic,(243,254,255),flare)
            elif scene=='camp' and .41<t<1.97:
                u=(t-1.08)/.62
                lamp=.85*math.exp(-u*u*6.)
                soft_disc(pic,(.5-.78*u)*w,.48*h,.93*max(w,h),(255,169,52),lamp)
                soft_disc(pic,(.5-.78*u)*w,.48*h,.62*max(w,h),(255,238,177),lamp)
            frame=np.clip(pic,0,255).astype(np.uint8)
            encoder.stdin.write(frame.tobytes())
        encoder.stdin.close()
        if encoder.wait(timeout=90):
            raise ValueError('视频压制未完成。')
    decoded=run(ff,'-xerror','-i',movie,'-map','0:v:0','-map','0:a:0','-progress','pipe:1','-f','null','-')
    if f'frame={FPS*DURATION}\n'.encode() not in decoded:
        raise ValueError('成片帧数复核失败。')
    run(ff,'-y','-i',movie,'-vf',r'select=eq(n\,9)+eq(n\,22)+eq(n\,32)+eq(n\,44)+eq(n\,68)+eq(n\,115),'
        'scale=220:-2,tile=6x1:padding=2:color=white','-frames:v','1','-q:v','2',tmp/(scene+'.jpg'))
    return movie.name


def main(argv=None):
    ap=argparse.ArgumentParser(description='把透明 Blender 旋转帧合成四种 6 秒商品短片。')
    ap.add_argument('--frames',type=local,required=True)
    ap.add_argument('--art',type=local,default=Path(__file__).resolve().parents[1]/'public'/'art')
    ap.add_argument('--out',type=local,required=True)
    ap.add_argument('--scene',choices=('all',*SCENES),default='all')
    ap.add_argument('--ratio',choices=('9:16','16:9'),default='9:16')
    ap.add_argument('--size',type=int,default=720)
    a=ap.parse_args(argv)
    if not 320<=a.size<=1080 or a.size%2:
        raise ValueError('短边使用 320 至 1080 的偶数。')
    if a.out.exists():
        raise ValueError('请指定新的输出目录。')
    ff=executable()
    w,h=a.size,round(a.size*8/9)*2
    if a.ratio=='16:9':
        w,h=h,w
    jobs=SCENES if a.scene=='all' else (a.scene,)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as tmpdir:
        tmp=Path(tmpdir)
        views=load_turn(ff,a.frames,tmp,a.size)
        with ThreadPoolExecutor(max_workers=2) as pool:
            files=list(pool.map(lambda name:render(ff,views,a.art,name,tmp,w,h),jobs))
        a.out.mkdir()
        for name in jobs:
            for suffix in ('.mp4','.jpg'):
                (tmp/(name+suffix)).replace(a.out/(name+suffix))
    return {'ok':True,'directory':str(a.out),'movies':files,'size':[w,h],'frames':FPS*DURATION,
            'fps':FPS,'product_views':len(views),'seconds':DURATION}


if __name__=='__main__':
    try:
        print(json.dumps(main(),ensure_ascii=False))
    except (ValueError,OSError,subprocess.SubprocessError) as e:
        print(json.dumps({'ok':False,'error':str(e)},ensure_ascii=False),file=sys.stderr)
        sys.exit(1)

