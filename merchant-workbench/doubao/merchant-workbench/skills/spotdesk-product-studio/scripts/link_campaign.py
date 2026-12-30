"""From a product page or local assets to two cuts. No publisher login or upload."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if __package__:
    from . import catalog, channels, signals, reels, review, creatives, local_assets, market_pack, motion
else:
    import catalog, channels, signals, reels, review, creatives, local_assets, market_pack, motion

HERE = Path(__file__).resolve().parent

def save(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def shape(p):
    # Only a verified category and a compatible silhouette allow a pre-built asset.
    name=p.get('name','').lower()
    if p['category']=='garment' and re.search(r'fleece.*jacket|zip.up fleece|full.zip fleece|立领抓绒', name):
        if not re.search(r'hood|半拉链|half.zip|pullover',name):
            return 'garment'
    if p['category']=='headphones' and re.search(r'over.ear|头戴',name) and 'earbuds' not in name:
        return 'headphones'
    return 'shape'

def shade(p):
    name=p.get('color','').lower()
    if re.fullmatch('#[0-9a-f]{6}',name):
        return name
    palette={'black':'#202325','grey':'#818284','gray':'#818284','green':'#3e6349',
             'white':'#efeee7','blue':'#43587a','red':'#be383a','navy':'#2a3444',
             'brown':'#695248','pink':'#e09b9c','beige':'#cfc0a6'}
    return next((v for k,v in palette.items() if k in name),'#85878a')

def candidates(p):
    # A person's silhouette or a close-up of a component cannot represent a product.
    return [r for r in p['images'] if r.get('role')=='product' and
            not re.search(r'\b(model wearing|person|wearing|people|close.up|worn|interior|lifestyle|group)\b',
                          r.get('alt',''),re.I)][:3]

def render(cmd,out,log,*,wait=6,idle=540,limit=2400):
    """Use completed files as a heartbeat. Slow but advancing frames keep their budget."""
    start=last=time.monotonic()
    count=-1
    keyboard='--keyboard' in cmd
    if keyboard and limit==2400:
        limit=3600
    with subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT) as proc:
        try:
            while True:
                try:return proc.wait(timeout=wait)
                except subprocess.TimeoutExpired:pass
                now=time.monotonic()
                done=sum(int((out/name).exists()) for name in ('product.glb','product.blend'))
                done+=sum(1 for f in (out/'frames').glob('*.png') if f.stat().st_size)
                usage=0
                if keyboard:
                    # Temporary animation frames disappear when encoding completes.
                    for frame in out.glob('usage-*/*.png'):
                        try:
                            if frame.stat().st_size:usage+=1
                        except FileNotFoundError:
                            pass
                    done+=usage
                if done>count:
                    count=done
                    last=now
                    if usage:print('键盘场景 '+str(usage)+'/144 帧',flush=True)
                    elif done>=2:print('三维预览 '+str(done-2)+'/24 帧',flush=True)
                if now-last>=idle or now-start>=limit:
                    log.write(b'\nRender timed out.\n')
                    raise subprocess.TimeoutExpired(cmd,now-start)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

def model(p, folder, ff, ensure):
    template=shape(p)
    sources=candidates(p)
    if not sources:
        return '未取得独立商品全图，已使用实拍剪辑。'
    cmd=ensure()
    if not cmd:return '本次未启用三维组件，已使用实拍剪辑。'
    print('3/5 根据商品外观制作三维示意',flush=True)
    files=['product.blend','product.glb','recipe.json','front.png']+[f'frames/{i:04d}.png' for i in range(1,25)]
    with (folder/'render.log').open('wb') as log:
        for idx,row in enumerate(sources):
            with tempfile.TemporaryDirectory(dir=folder) as wd:
                out=Path(wd)/'mesh'
                args=['--out',str(out),'--size','512','--samples','2','--frames','24','--color',shade(p)]
                if template=='shape':
                    image=Path(wd)/'input.png'
                    # Limit dimensions before Blender receives the image. Preserve real alpha.
                    result=subprocess.run([ff,'-v','error','-nostdin','-threads','2','-i',str(folder/row['file']),
                        '-vf','scale=1080:1080:force_original_aspect_ratio=decrease:flags=lanczos,format=rgba',
                        '-frames:v','1','-threads','1',str(image)],stdout=log,stderr=subprocess.STDOUT,timeout=120)
                    if result.returncode:continue
                    args+=['--image',str(image),'--category',p['category'],'--arc','36']
                status=render([*cmd,template,*args],out,log)
                if status or not all((out/f).is_file() and (out/f).stat().st_size for f in files):
                    continue
                if (out/'product.glb').read_bytes()[:4]!=b'glTF':continue
                data=json.loads((out/'recipe.json').read_text(encoding='utf-8'))
                data['reference_file']=row['file']
                data['reference_sha256']=row.get('sha256','')
                save(out/'recipe.json',data)
                out.rename(folder/'model')
                p['modelType']=template
                return ''
    return '商品轮廓不清晰或模型验证未通过，已改用实拍剪辑。可换用完整的单品白底图。'

def render_concept(folder, ensure, *, keyboard=False):
    # A named demo is an independent source, never a fallback for a specific SKU.
    cmd = ensure()
    if not cmd:
        raise ValueError('原创样机需要三维组件。本次未生成商品，不能改用其他型号。')
    target = folder/'model'
    with (folder/'render.log').open('wb') as log:
        args = [*cmd,'jetfan','--out',str(target)]
        if keyboard:
            args.append('--keyboard')
        if render(args,target,log):
            raise ValueError('概念样机渲染未完成，请核对 render.log。')
    files=['product.blend','product.glb','recipe.json']+[f'frames/{i:04d}.png' for i in range(1,25)]
    if (not all((target/f).is_file() and (target/f).stat().st_size for f in files) or
            (target/'product.glb').read_bytes()[:4]!=b'glTF'):
        raise ValueError('样机文件不齐全，未继续剪辑。')
    images = folder/'images'
    images.mkdir()
    views = [('hero','product','Three-quarter view'),('nozzle','detail','Nozzle'),
             ('side','product','Side'),('rear','detail','Intake grille')]
    rows=[]
    for key,role,alt in views:
        filename=key+'.png'
        source=target/filename
        data=source.read_bytes()
        w,h=catalog.dimensions(data,'image/png')
        if min(w,h)<480 or max(w,h)>4096 or len(data)>16*1024*1024:
            raise ValueError('样机视图尺寸异常，请检查 '+filename)
        source.rename(images/filename)
        rows.append(dict(file='images/'+filename,role=role,view=key,alt=alt,
                         width=w,height=h,sha256=hashlib.sha256(data).hexdigest()))
    if not (target/'front.png').is_file():
        shutil.copyfile(target/'frames'/'0001.png',target/'front.png')
    p=dict(name='Turbo Jet Fan Concept',category='other',color='Graphite',url='',images=rows,
           modelType='jetfan',source='Blender · 原创手持涡轮风扇样机',concept=True,
           usage='原创概念设计，非实物拍摄。仅供内部选题与打样，不代表量产型号、性能、配件或供货承诺。')
    save(folder/'product.json',p)
    return p

def run(url, market, folder, tools, *, images=None, name='', color='', style=None, campaign=None,
        concept=None, bundle=False, assets=None):
    if bundle and not campaign:
        raise ValueError('横竖视频和图文制作需要 --campaign 营销方案。')
    if assets is not None:
        if url or images or name or color or style or concept is not None:
            raise ValueError('使用本地素材时只从清单读取商品信息，不混用网址、样机或其他画面。')
        spec=local_assets.load(assets)
    elif concept is not None:
        if concept!='jetfan' or url or images or name or color or style or not campaign:
            raise ValueError('概念制作仅接受独立样机、市场和营销文件，不混用商品链接或外部图片。')
    else:
        catalog.check_url(url)
    brief=creatives.load(campaign) if campaign is not None else None
    options={'campaign':brief} if brief else {}
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())) or folder.is_symlink():
        raise ValueError('这个目录已有文件，请指定新的项目子目录。')
    folder.mkdir(parents=True,exist_ok=True)
    folder=folder.resolve()
    ff,ensure,tool_report=tools
    if assets is not None:
        print('按商品清单读取本机图片与所选视频片段',flush=True)
        clips=motion.extract(ff,folder,spec) if spec['videos'] else None
        try:
            p=local_assets.prepare(spec,folder,ff,motion_clips=clips)
        except Exception:
            if clips:
                shutil.rmtree(folder/'motion')
            raise
        if clips:
            p['motion']=clips
            if spec.get('simulation'):
                p['simulation']=True
                p['usage']+=' 场景为模拟演示，未证明产品真实效果。'
            if spec.get('framing')=='keyboard':
                p['framing']='keyboard'
                p['usage']+=' 竖版跟随键盘上方的风扇取景，气流与碎屑运动均为模拟。'
        save(folder/'product.json',p)
        trends={'items':[],'sources':[],'note':'本地素材制作，未抓取商品页或检索新闻。'}
        save(folder/'trends.json',trends)
        tool_report={**tool_report,'blender':'skipped','offline':True}
        issues=[p['usage']]
        print(p['usage'],flush=True)
        warning=''
    elif concept:
        print('制作原创涡轮风扇样机与四个产品视角',flush=True)
        p=render_concept(folder,ensure,keyboard=bundle)
        if bundle:
            demo=folder/'model'/'usage.mp4'
            if not demo.is_file() or demo.is_symlink() or demo.resolve()!=demo:
                raise ValueError('缺少样机使用动画，未用商品轮播替代。')
            p['motion']=motion.extract(ff,folder,{'videos':[(demo,'scene')]})
            p['framing']='keyboard'
            p['usage']+=' 场景为键盘缝隙清洁的三维动画示意，气流与碎屑运动均为模拟，未实测性能。'
            save(folder/'product.json',p)
        # Campaign evidence comes from --playbooks. No news or product lookup is required.
        trends={'items':[],'sources':[],'note':'参考依据见营销案例页，未检索其他新闻。'}
        save(folder/'trends.json',trends)
        warning=''
        issues=[]
    else:
        print('1/5 核实商品和来源',flush=True)
        p=catalog.discover(url,folder,images=images,name=name,color=color)
        print('2/5 '+p['name']+' · '+str(len(p['images']))+' 张图，查证近 72 小时选题',flush=True)
        trends=signals.collect(p['category'],market,keyword=signals.product_hint(p))
        save(folder/'trends.json',trends)
        issues=[]
        try:
            warning=model(p,folder,ff,ensure)
            if warning and tool_report.get('reason'):warning=tool_report['reason']+' 已使用实拍剪辑。'
        except subprocess.TimeoutExpired:
            warning='三维制作等待超时，已使用实拍剪辑。电脑空闲时可重试，组件会自动复用。'
        except (ValueError,OSError,subprocess.SubprocessError) as err:
            warning='三维输出未通过检查，详见 render.log，继续实拍剪辑。'
    if warning:
        issues.append(warning)
        print(warning,flush=True)
    has_model=assets is None and not warning
    opener=reels.prepare_opener(ff,folder,style,issues) if style else None
    if opener:
        print('开场 · '+opener['title']+(' · 实拍转场' if warning else ' · 商品模型入画'),flush=True)
    print('4/5 剪辑和解码检查',flush=True)
    clips={}
    for key in ('youtube','tiktok'):
        try:
            if bundle and key=='youtube':
                clips[key]=reels.compose_landscape(ff,folder,p,has_model,trends,campaign=brief)
                continue
            clips[key]=reels.compose(ff,folder,p,key=='youtube',has_model,trends,
                                     style=opener['style'] if opener else None,**options)
        except (OSError,RuntimeError,subprocess.SubprocessError) as err:
            issues.append(key+' 未完成 '+str(err)[-480:])
    print('5/5 审片页、发布草稿和复盘表',flush=True)
    channels.write(folder,p,trends,market,clips,**options,**({'bundle':True} if bundle else {}))
    info=dict(product=p['name'],color=p['color'],market=market,images=len(p['images']),
              topicCount=len(trends['items']),model=has_model,modelType=p.get('modelType'),
              clips=clips,notes=issues,tools=tool_report,
              disclosure=('' if concept or assets is not None else '外观示意按参考图估算，无实物测量。')+p['usage'])
    if assets is not None:
        info['localAssets']=p['localAssets']
    if p.get('motion'):
        info['motion']=dict(kind='simulation' if p.get('concept') or p.get('simulation') else 'local-video',
                            segments=len(p['motion']),frames=sum(row['frames'] for row in p['motion']),
                            fps=reels.FPS,silent=True)
    elif assets is not None:
        info['motion']=dict(kind='photo-preview',segments=0,frames=0)
    if brief:
        try:
            info.update(creatives.write(ff,folder,p,brief))
            if bundle:
                info['bundle']=True
                info.update(creatives.write_post(folder,p,brief,market))
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as err:
            issues.append('海报或图文未完成 '+str(err)[-400:])
        if bundle:
            # Retain the listing even if an individual poster or clip failed.
            try:
                info.update(market_pack.write(folder,p,info,brief,market))
            except (OSError,RuntimeError,ValueError) as err:
                issues.append('上架与发布文案未完成 '+str(err)[-400:])
    if opener:
        info.update(style=opener['style'],requestedStyle=style,opener=opener)
        info['disclosure']+=' 开场「'+opener['title']+'」'+(
            '使用本商品图制作柔光转场。' if opener['style']=='cover' else
            '使用创意插画，仅作视觉转场，不代表商品实测、真实事件或品牌合作。')
    save(folder/'report.json',info)
    review.write(folder,p,trends,info)
    print(folder,flush=True)
    print(json.dumps(info,ensure_ascii=False),flush=True)
    return (len(clips)==2 and (brief is None or bool(info.get('posters')))
            and (not bundle or bool(info.get('post') and info.get('marketPack'))))

def main(tools=None):
    if tools is None:
        # Convenience for development. Production enters through start.sh / start.ps1.
        if sys.platform=='darwin':
            return subprocess.call(['/bin/sh',str(HERE/'start.sh'),*sys.argv[1:]])
        if sys.platform=='win32':
            return subprocess.call(['powershell.exe','-NoProfile','-File',str(HERE/'start.ps1'),*sys.argv[1:]])
        raise RuntimeError('请选择 macOS 或 Windows 本地运行')
    ap=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    source=ap.add_mutually_exclusive_group(required=True)
    source.add_argument('--url')
    source.add_argument('--assets',type=Path,help='本机素材 JSON 清单，使用同目录的商品图片或连续视频')
    source.add_argument('--concept',choices=['jetfan'],help='使用独立的原创风扇样机制作内部草稿')
    source.add_argument('--revise',type=Path,help='从完整的本地成片目录续改')
    ap.add_argument('--channel',choices=['tiktok','youtube'])
    ap.add_argument('--hook',help='替换选中频道的开场及标题')
    ap.add_argument('--cta',help='替换选中频道的收尾及简介引导语')
    ap.add_argument('--start-date',help='七天计划首日 YYYY-MM-DD')
    ap.add_argument('--market',choices=['US','GB','DE','JP'])
    ap.add_argument('--out',type=Path,required=True)
    ap.add_argument('--image',action='append')
    ap.add_argument('--name',default='')
    ap.add_argument('--color',default='')
    ap.add_argument('--photos-only',action='store_true')
    ap.add_argument('--style',choices=tuple(reels.STYLES),help='选择短片开场创意')
    ap.add_argument('--bundle',action='store_true',help='横屏 YouTube、竖屏 TikTok 与可编辑图文帖')
    ap.add_argument('--campaign',type=Path,help='本地营销 JSON，按案例方法重做两条短片和两张海报')
    args=ap.parse_args()
    try:
        if args.revise is not None:
            if args.market or args.image or args.name or args.color or args.photos_only or args.style or args.bundle:
                ap.error('续改使用原商品、市场与开场创意，不接受新的制作参数。')
            if __package__:
                from . import revise
            else:
                import revise
            revise.run(args.revise,args.out,args.channel,tools,hook=args.hook,cta=args.cta,
                       start_date=args.start_date,campaign=args.campaign)
            return 0
        if args.concept and args.photos_only:
            ap.error('原创样机需要建模，请移除 --photos-only。')
        if any(x is not None for x in (args.channel,args.hook,args.cta,args.start_date)):
            ap.error('修改字幕或排期时请用 --revise 指定旧项目。')
        return 0 if run(args.url,args.market or 'US',args.out.expanduser(),tools,images=args.image,
                        name=args.name,color=args.color,style=args.style,campaign=args.campaign,
                        concept=args.concept,bundle=args.bundle,assets=args.assets) else 2
    except Exception as exc:
        print('未完成本轮制作。'+str(exc)[:450],file=sys.stderr)
        return 1

if __name__=='__main__':
    sys.exit(main())

