"""Local URL-to-review pipeline. No account access, installation, posting or payment."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if __package__:
    from . import catalog, channels, signals, reels
else:
    import catalog, channels, signals, reels

HERE = Path(__file__).resolve().parent

def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def binaries():
    py = [Path(sys.executable)]
    cached = Path.home()/'.cache'/'vela-blender'/'env'
    py += [cached/f for f in ['bin/python','Scripts/python.exe'] if (cached/f).is_file()]
    ff = shutil.which('ffmpeg')
    bpy = None
    for p in py:
        try:
            result = subprocess.run([str(p),'-I','-c',
                "import importlib.util as u; print(int(bool(u.find_spec('bpy')))); print(__import__('imageio_ffmpeg').get_ffmpeg_exe() if u.find_spec('imageio_ffmpeg') else '')"],
                capture_output=True,text=True,timeout=12)
            lines=result.stdout.splitlines()
            if lines and lines[0]=='1' and not bpy:
                bpy=[str(p),'-I']
            if not ff and len(lines)>1 and Path(lines[-1]).is_file():
                ff=lines[-1]
        except (OSError,subprocess.TimeoutExpired):
            pass
    full=shutil.which('blender') or '/Applications/Blender.app/Contents/MacOS/Blender'
    if not bpy and Path(full).is_file():
        bpy=[full,'--background','--factory-startup','--python-exit-code','1','--python']
    return ff,bpy

def shape(p):
    # Prefer omitting the model over substituting unrelated packaging, earbuds, hoodies etc.
    title=p['name'].lower()
    kind=p['category']
    if kind=='garment' and (re.search(r'fleece.*jacket|zip.up fleece|full.zip fleece|立领抓绒',title)
            and not re.search(r'hood|半拉链|half.zip|pullover',title)):
        return kind
    if kind=='headphones' and re.search(r'over.ear|fairbuds xl|头戴',title) and 'earbuds' not in title:
        return kind
    return None

def shade(p):
    palette={'stonewash':'#85878a','forest green':'#355548','black':'#202325','grey':'#818284',
             'gray':'#818284','green':'#3e6349','white':'#efeee7','blue':'#43587a','red':'#be383a',
             'navy':'#2a3444','brown':'#695248','pink':'#e09b9c','beige':'#cfc0a6'}
    name=p.get('color','').lower()
    if re.fullmatch('#[0-9a-f]{6}',name):
        return name
    return next((v for k,v in palette.items() if k in name),'#85878a')

def model(p, folder, cmd):
    template=shape(p)
    if not template:
        return '没有匹配的三维款式，仅使用原图剪辑。'
    if not cmd:
        return '未发现可用的 Blender 或 bpy，保留实拍版。'
    script=HERE/(template+'.py')
    if not script.exists():
        script=HERE.parent/'blender'/script.name
    dest=folder/'model'
    print('3/5 Blender · '+template,flush=True)
    with (folder/'render.log').open('wb') as log:
        result=subprocess.run([*cmd,str(script),*(['--'] if '--background' in cmd else []),
              '--out',str(dest),'--color',shade(p),'--frames','24','--size','512','--samples','2'],
              stdout=log,stderr=subprocess.STDOUT,timeout=520)
    files=['product.blend','product.glb','recipe.json','front.png']+[f'frames/{i:04d}.png' for i in range(1,25)]
    if result.returncode or not all((dest/f).is_file() and (dest/f).stat().st_size for f in files):
        return '三维输出不完整，详见 render.log。保留实拍版。'
    return ''

def run(url, market, folder):
    catalog.check_url(url)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())) or folder.is_symlink():
        raise ValueError('这个目录已有文件，请指定新的项目子目录。')
    folder.mkdir(parents=True,exist_ok=True)
    folder=folder.resolve()
    print('1/5 核实商品和来源',flush=True)
    p=catalog.discover(url,folder)
    print('2/5 '+p['name']+' · '+str(len(p['images']))+' 张图，查证近 72 小时选题',flush=True)
    trends=signals.collect(p['category'],market)
    save(folder/'trends.json',trends)
    ff,cmd=binaries()
    issues=[]
    try:
        warning=model(p,folder,cmd)
    except (OSError,subprocess.TimeoutExpired) as err:
        warning='未完成三维渲染 '+str(err)[:180]
    if warning: issues.append(warning)
    print('4/5 剪辑和解码检查',flush=True)
    clips={}
    if ff:
        for key in ('youtube','tiktok'):
            try:
                clips[key]=reels.compose(ff,folder,p,key=='youtube',not warning,trends)
            except (OSError,RuntimeError,subprocess.TimeoutExpired) as err:
                issues.append(key+' 未完成 '+str(err)[-480:])
    else:
        issues.append('未找到 FFmpeg，请在有 FFmpeg 与 libass 的设备制作视频。')
    print('5/5 发布草稿和复盘表',flush=True)
    channels.write(folder,p,trends,market,clips)
    info=dict(product=p['name'],color=p['color'],market=market,images=len(p['images']),
              topicCount=len(trends['items']),model=not warning,clips=clips,notes=issues,
              disclosure='外观示意按参考图估算，无实物测量。'+p['usage'])
    save(folder/'report.json',info)
    text=['# '+reels.clean(p['name'],120),'',p['source']+'  ',p['usage'],'',
          '## 看成片','',*[f'- [{v}]({v}) · [六镜抽查]({v[:-4]}-check.jpg)' for v in clips.values()]]
    if not warning:
        text+=['','[三维源文件](model/product.blend) · [GLB](model/product.glb) · [正面图](model/front.png)','',
               '按公开照片估计比例与配色。模型不含品牌标识，不作为原厂图或打版数据。']
    text+=['','## 选题与运营','','[两平台发布草稿](channels.md) · [七天表](7days.csv) · [原图来源](product.json) · [近期选题](trends.json)','',
           '本轮检索 '+trends['checkedAt']+'。近期报道仅作选题参考，未核实平台热度。' if trends['items'] else '没有可验证的近期相关报道，使用常规创意。']
    for row in trends['items'][:3]:
        text+=['',f"- {row['date']} [{reels.clean(row['title'],150)}]({row['url']}) · {row['source']} · {row['angle']}"]
    if issues:text+=['','## 仍需处理','',*issues]
    (folder/'README.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
    print(folder,flush=True)
    print(json.dumps(info,ensure_ascii=False),flush=True)
    return len(clips)==2

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--url',required=True)
    ap.add_argument('--market',choices=['US','GB','DE','JP'],default='US')
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    try:
        return 0 if run(args.url,args.market,args.out.expanduser()) else 2
    except Exception as exc:
        print('未完成本轮制作。'+str(exc)[:450],file=sys.stderr)
        return 1

if __name__=='__main__':
    sys.exit(main())

