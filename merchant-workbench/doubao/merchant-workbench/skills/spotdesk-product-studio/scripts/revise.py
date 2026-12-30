"""Revise one existing local campaign. No discovery, downloads, or modelling."""
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import tempfile

if __package__:
    from . import channels, reels, review, creatives, market_pack, motion
else:
    import channels, reels, review, creatives, market_pack, motion

CLIPS = {'tiktok': 'TikTok.mp4', 'youtube': 'YouTube-Shorts.mp4'}
BUNDLE = {**CLIPS, 'youtube':'YouTube.mp4'}
SEQUENCE = 'model/frames/%04d.png'
IMAGE = re.compile(r'images/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,126}\.(?:png|jpe?g|webp)', re.I)
MB = 1024*1024


def _paths(source, destination):
    src, dst = (Path(p).expanduser() for p in (source,destination))
    if any('..' in p.parts or not p.name or p.is_symlink() for p in (src,dst)):
        raise ValueError('请直接指定原项目及同级新目录，不使用上级跳转或符号链接。')
    if not src.is_dir():
        raise ValueError('没有找到原项目目录。')
    src=src.resolve(strict=True)
    if dst.parent.resolve()!=src.parent:
        raise ValueError('新版必须放在原项目的同级新目录。')
    if dst.exists():
        raise ValueError('新目录已存在，请换一个名称，保留原有作品。')
    return src,src.parent/dst.name


def _text(value, label):
    if value is None:
        return None
    if (not isinstance(value,str) or not value.isprintable() or not value.strip()
            or len(value.strip())>72 or not re.search('[A-Za-z]',value)
            or re.search(r'[^\x20-\x7e‘’“”–—…£€áéíóúñüÁÉÍÓÚÑÜ¿¡äößÄÖẞ]|[{}\\<>`]|https?://|www\.',value,re.I)
            or value.strip()[0] in '=+-@'):
        raise ValueError(label+'请用 1–72 字符的单行字幕，不附网址、公式或控制指令。')
    return ' '.join(value.split())


def _day(value):
    if value is None:
        return None
    try:
        day=date.fromisoformat(value)
        if day.isoformat()==value and day<=date.max-timedelta(days=6):
            return day
    except (ValueError,TypeError):
        pass
    raise ValueError('首日请填写有效的 YYYY-MM-DD 日期，并预留完整七天。')


def _file(src, relative, limit=512*MB):
    """All paths are fixed by this module or the strict image allow-list."""
    path=src/relative
    if (path.is_symlink() or path.resolve()!=path or src not in path.parents or
            not path.is_file() or not 0<path.stat().st_size<=limit):
        raise ValueError('原项目文件缺少、过大或位置异常：'+relative)
    return path


def _json(src, relative):
    return json.loads(_file(src,relative,4*MB).read_text(encoding='utf-8-sig'))


def _copy(src, work, name, *, limit=512*MB):
    path=_file(src,name,limit)
    out=work/name
    out.parent.mkdir(parents=True,exist_ok=True)
    # Never use hard links: editing a copied project later must leave its source intact.
    shutil.copyfile(path,out)
    return out


def _image(src, work, name, expected=None):
    output=_copy(src,work,name,limit=16*MB)
    with output.open('rb') as f:
        sig=f.read(12)
    if not (sig.startswith((b'\x89PNG\r\n\x1a\n',b'\xff\xd8\xff')) or
            (sig.startswith(b'RIFF') and sig[8:12]==b'WEBP')):
        raise ValueError('原素材不是可复用的静态图片：'+name)
    if expected and hashlib.sha256(output.read_bytes()).hexdigest()!=expected:
        raise ValueError('原图片与素材清单不一致：'+name)


def _timeline(entries, images, model):
    if not isinstance(entries,list) or not 2<=len(entries)<=20:
        raise ValueError('原分镜清单不完整。')
    cursor=0
    for shot in entries:
        if not isinstance(shot,dict):
            raise ValueError('原分镜格式不正确。')
        source=shot.get('source')
        if not (source in images or (source==SEQUENCE and model)):
            raise ValueError('分镜引用了当前项目之外的素材。')
        for name in ('start','end'):
            n=shot.get(name)
            if not isinstance(n,(float,int)) or not math.isfinite(n) or not 0<=n<=120:
                raise ValueError('原分镜时间超出范围。')
        a,b=shot['start']*reels.FPS,shot['end']*reels.FPS
        if (abs(a-cursor)>.001 or abs(b-round(b))>.001 or b<=a or
                not isinstance(shot.get('headline'),str) or not isinstance(shot.get('shot'),str)
                or shot.get('zoom',1) not in (1,1.4)):
            raise ValueError('原分镜时间、字幕或裁切信息异常。')
        cursor=round(b)
    if entries[0]['source']==SEQUENCE or entries[-1]['source']==SEQUENCE:
        raise ValueError('首尾镜头须使用商品图。')
    return entries


def _assets(src,work,product,report):
    style=report.get('style')
    opener=report.get('opener')
    if style is not None or opener is not None:
        if (not isinstance(style,str) or style not in reels.STYLES or not isinstance(opener,dict)
                or opener.get('style')!=style or
                opener.get('background')!=('product' if style=='cover' else reels.ART_FILE)):
            raise ValueError('原项目的开场创意无效。')
        if style!='cover':
            digest=opener.get('sha256')
            if not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest):
                raise ValueError('缺少开场插画校验信息。')
            _image(src,work,reels.ART_FILE,digest)
    photos=product.get('images')
    if not isinstance(photos,list) or not 1<=len(photos)<=24:
        raise ValueError('原项目缺少完整的商品图清单。')
    filenames=set()
    for row in photos:
        name=row.get('file') if isinstance(row,dict) else None
        if not isinstance(name,str) or not IMAGE.fullmatch(name) or name in filenames:
            raise ValueError('图片必须来自原项目的 images 目录，且不能重复。')
        _image(src,work,name,row.get('sha256'))
        filenames.add(name)
    if 'motion' in product:
        for clip in motion.validate(product['motion']):
            motion.checked(src,clip)
            name=clip['file']
            copied=_copy(src,work,name,limit=motion.MAX_BYTES)
            if motion.digest(copied)!=clip['sha256']:
                raise ValueError('原场景视频与素材清单不一致。')
            filenames.add(name)
    if report.get('model'):
        for name in ('model/product.glb','model/product.blend','model/recipe.json'):
            _copy(src,work,name)
        _image(src,work,'model/front.png')
        for i in range(1,25):
            _image(src,work,SEQUENCE%i)
    return filenames


def _carry_campaign(src,work,report):
    if not any(key in report for key in ('campaign','posters','campaignHashes')):
        return
    hashes=report.get('campaignHashes')
    if (report.get('campaign')!=creatives.BRIEF or report.get('posters')!=creatives.POSTERS
            or not isinstance(hashes,dict)):
        raise ValueError('原项目的营销素材清单不完整。')
    for name in [creatives.BRIEF,*creatives.POSTERS.values()]:
        copied=_copy(src,work,name,limit=creatives.LIMIT if name==creatives.BRIEF else 16*MB)
        if hashes.get(name)!=creatives.digest(copied):
            raise ValueError('原项目的营销文件与记录不一致。')
    if creatives.load(work/creatives.BRIEF)['method']!=report.get('method'):
        raise ValueError('原项目的营销方法与记录不一致。')


def run(source,destination,channel,tools,*,hook=None,cta=None,start_date=None,campaign=None):
    brief=creatives.load(campaign) if campaign is not None else None
    if brief and any(v is not None for v in (channel,hook,cta)):
        raise ValueError('--campaign 将重做两条短片和两张图，请勿同时指定单条视频的修改参数。')
    if not brief and channel not in CLIPS:
        raise ValueError('请选择 --channel tiktok 或 --channel youtube。')
    if not brief and all(v is None for v in (hook,cta,start_date)):
        raise ValueError('至少提供一项改动，如 --hook、--cta 或 --start-date。')
    hook,cta,first=_text(hook,'开场'),_text(cta,'收尾'),_day(start_date)
    src,out=_paths(source,destination)
    ff,_,tool_info=tools
    if (hook or cta or brief) and not ff:
        raise ValueError('本机缺少已缓存的剪辑组件，仍可单独调整七天排期。')
    print('1/3 核对原项目和素材清单',flush=True)
    report=_json(src,'report.json')
    product=_json(src,'product.json')
    trends=_json(src,'trends.json')
    bundle=isinstance(report,dict) and report.get('bundle') is True
    clips=BUNDLE if bundle else CLIPS
    if (not all(isinstance(doc,dict) for doc in (product,trends,report))
            or report.get('clips')!=clips or not product.get('name')
            or report.get('product')!=product['name'] or not isinstance(report.get('model'),bool)
            or not isinstance(report.get('market'),str)):
        raise ValueError('请指定已有两条成片和完整制作记录的项目目录。')
    # Only known media and manifests cross the boundary. Old HTML, scripts,
    # logs, user files and stale review previews never enter the new project.
    with tempfile.TemporaryDirectory(dir=src.parent,prefix='.spotdesk-revise-') as tmp:
        work=Path(tmp)
        for name in ('product.json','trends.json'):
            _copy(src,work,name,limit=4*MB)
        images=_assets(src,work,product,report)
        if not brief:
            _carry_campaign(src,work,report)
        timelines={}
        for key,movie in clips.items():
            stem=movie[:-4]
            manifest=stem+'-shots.json'
            timelines[key]=_timeline(_json(src,manifest),images,report['model'])
            if product.get('motion'):
                motion.plan(product,None,bundle and key=='youtube',timelines[key])
            style=report.get('style')
            expected=reels.opening_spec(style,report['model'],key=='youtube') if style and not (bundle and key=='youtube') else None
            if timelines[key][0].get('opener')!=expected:
                raise ValueError('原项目的开场创意与分镜不一致。')
            if not brief and (key!=channel or not (hook or cta)):
                for path in (movie,manifest,stem+'-check.jpg'):
                    _copy(src,work,path)
        shots=timelines[channel or 'tiktok']
        calendar=channels.revision_calendar(_file(src,'7days.csv',4*MB),channel,
                                            hook,cta,first,shots[-1].get('cta'))
        if hook:
            shots[0].update(headline=hook,hook=hook)
            shots[0].pop('topicSource',None)
        if cta:
            shots[-1].update(headline=cta,shot=cta,cta=cta)
        if brief:
            print('2/3 沿用原商品素材，制作双平台短片与两版海报',flush=True)
            for key in clips:
                if bundle and key=='youtube':
                    reels.compose_landscape(ff,work,product,report['model'],trends,campaign=brief)
                    continue
                reels.compose(ff,work,product,key=='youtube',report['model'],trends,
                              style=report.get('style'),campaign=brief)
            report.update(creatives.write(ff,work,product,brief))
        elif hook or cta:
            print('2/3 只重剪 '+clips[channel]+'，沿用原镜头和时长',flush=True)
            if bundle and channel=='youtube':
                reels.compose_landscape(ff,work,product,report['model'],trends,
                                        campaign=creatives.load(work/creatives.BRIEF),previous=shots)
            else:
                reels.compose(ff,work,product,channel=='youtube',report['model'],trends,
                              previous=shots,style=report.get('style'))
        else:
            print('2/3 只调整排期，两条视频保持原样',flush=True)
        print('3/3 同步发布稿、七天表和审片页',flush=True)
        if bundle:
            report.update(creatives.write_post(work,product,creatives.load(work/creatives.BRIEF),report['market']))
        channels.write(work,product,trends,report['market'],clips,calendar=calendar,campaign=brief,
                       **({'bundle':True} if bundle else {}))
        if bundle:
            report.update(market_pack.write(work,product,report,creatives.load(work/creatives.BRIEF),report['market']))
        fields=[key for key,value in [('hook',hook),('cta',cta),('startDate',first),('campaign',brief)] if value]
        report['revision']=dict(channel=channel or 'both',hook=brief['hook'] if brief else shots[0].get('hook'),
                                cta=brief['cta'] if brief else shots[-1].get('cta'),
                                startDate=calendar[1][0][0],changed=fields)
        report['tools']={**tool_info,'encoder':'cached' if hook or cta or brief else 'skipped',
                         'blender':'reused' if report['model'] else 'skipped','offline':True}
        report.setdefault('notes',[])
        (work/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        review.write(work,product,trends,report)
        # Reserve a fresh sibling with an exclusive mkdir only after every
        # operation has succeeded. A concurrent revision cannot overwrite it.
        out.mkdir(mode=0o700,exist_ok=False)
        for path in work.iterdir():
            path.rename(out/path.name)
    print(out,flush=True)
    print(json.dumps(report,ensure_ascii=False),flush=True)
    return report
