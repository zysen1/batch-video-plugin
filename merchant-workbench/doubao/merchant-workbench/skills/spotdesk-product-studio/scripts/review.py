"""Offline review sheet. Only the current job's local deliverables are linked."""
import base64
import csv
import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

if __package__:
    from .channels import LANGUAGES
else:
    from channels import LANGUAGES

HOOK_EXAMPLES = {'en':'Take a closer look.', 'es':'Mira este detalle.', 'de':'Schau genauer hin.'}

HEAD="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>商品短片 · 内部审阅</title><style>
*{box-sizing:border-box}body{background:#f4f5f1;color:#142f29;margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
main{max-width:1080px;margin:auto;padding:20px 28px 42px}header,nav,.links,summary,footer{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{border-bottom:1px solid #d1d8d2;padding-bottom:16px;margin-bottom:24px}header b{font-size:17px}em{font-style:normal;background:#d7edcd;color:#275338;font-weight:bold;padding:4px 12px;border-radius:6px}
small,footer,.meta{color:#54665f;font-size:13px}article{display:grid;grid-template-columns:minmax(260px,37%) minmax(0,1fr);gap:clamp(28px,6vw,80px);align-items:start}
video{background:#152c25;width:100%;display:block;border-radius:19px;aspect-ratio:9/16;box-shadow:0 12px 35px #0f231420}h1{letter-spacing:-1.2px;font-size:clamp(31px,3.4vw,48px);line-height:1.13;margin:8px 0 15px;overflow-wrap:anywhere}
h2{font-size:16px;margin:0 0 8px}p{margin:0 0 7px;overflow-wrap:anywhere}.idea{border-left:3px solid #879f58;padding:0 12px;font-size:14px;margin:18px 0}
button,a{cursor:pointer;font:inherit;color:inherit}a{text-underline-offset:4px;text-decoration-color:#749589}
button{border:0;background:none;padding:8px 0;border-bottom:3px solid transparent}nav{justify-content:flex-start;gap:16px;border-bottom:1px solid #b6c9bc}
button[aria-selected="true"]{border-color:#285d4b;font-weight:700}.copy{font-size:13px;margin-left:auto}.draft{background:white;border-radius:16px;margin-top:16px;padding:18px 22px;border:1px solid #dce4dc}
.draft small{display:block;margin-bottom:3px}.draft p:first-of-type{font-weight:bold}footer{margin-top:18px}.links{justify-content:flex-start;gap:15px;margin:18px 0;font-size:14px}
summary{cursor:pointer;justify-content:flex-start}summary:before{content:"+"}.strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(84px,1fr));gap:9px;margin-top:14px}
.strip img{display:block;width:100%;aspect-ratio:1;object-fit:contain;background:#fff;border-radius:10px}.caption{margin-top:10px;text-align:center}.caption a{margin-left:14px}
[hidden]{display:none!important}video{max-height:74vh;object-fit:contain}.edits{display:grid;gap:9px;margin:16px 0 0}
.edits label{font-size:13px;display:grid;gap:6px;grid-template-columns:1fr auto;align-items:center}
.edits input,.edits button,textarea{font:inherit;border-radius:8px;padding:9px 10px;min-width:0;width:100%;border:1px solid #b6c9bc;background:#fff;color:#142f29}
.edits button{color:#fff;background:#215747;border-color:#215747;font-weight:bold}.edits input:focus{outline:2px solid #087f73}
.edits small{grid-column:span 2}textarea{height:126px}#feedback{font-size:13px;color:#245d46}
.versions{margin:0 0 12px;gap:15px}.versions button{padding-top:0}
@media(max-width:680px){main{padding:16px}article{grid-template-columns:1fr;gap:18px}video{width:min(298px,34vh);margin:auto}header{margin-bottom:15px}.draft{padding:14px}nav{gap:11px}.links{gap:12px}h1{font-size:25px}}
@media(max-width:350px){.edits label{grid-template-columns:1fr}.edits small{grid-column:1}.copy{margin-left:0}}
</style><main><header><b>商品短片　/　内部审阅</b><small>双平台运营稿　·　未经授权请勿发布</small></header>"""
SCRIPT=r"""
<script>
const data=__CUTS__,get=id=>document.getElementById(id),videos=[...document.querySelectorAll('video')];
let at=__AT__;
function choose(i){
  at=i;const c=data[i];
  document.querySelectorAll('nav [aria-selected]').forEach((b,j)=>b.setAttribute('aria-selected',String(j===i)));
  videos.forEach((v,j)=>{if(i!==j)v.pause();v.hidden=i!==j||!c.file;v.id=i===j?'screen':'alternate'});
  document.querySelector('article').classList.toggle('wide',!!c.wide);
  get('note').textContent=c.file?c.channel+(c.wide?' · 静音横屏 16∶9':' · 静音竖屏 9∶16')+(c.embedded?'':' · 需同目录原片'):'视频暂未完成';
  for(const [k,src] of [['open',c.file],['check',c.check]]){
    get(k).hidden=!src;if(src)get(k).href=src;else get(k).removeAttribute('href')
  }
  get('copy').textContent='复制文案';get('label').textContent=i?'封面短句':'标题';
  c.lines.forEach((s,j)=>get('line'+j).textContent=s);
  get('feedback').textContent='';get('manual').hidden=true;
  get('editLabel').textContent='修改 '+c.channel+' 开场 · 只重剪本条';
  get('hook').value=c.draft||'';
  get('edits').hidden=!data.every(x=>x.file);
}
get('hook').oninput=()=>{data[at].draft=get('hook').value};
async function copyText(text,button){
  const manual=get('manual');let done=false;
  try{await navigator.clipboard.writeText(text);done=true}
  catch{manual.hidden=false;manual.value=text;manual.select();try{done=document.execCommand('copy')}catch{}}
  manual.hidden=done;
  get('feedback').textContent=done?(button.id==='copy'?'已复制文案':'已复制。请粘贴到原豆包会话，确认后发送。'):'请手动复制下方内容';
  if(button.id==='copy')button.textContent=done?'已复制':'请手动复制';
}
get('copy').onclick=e=>copyText(data[at].lines.join('\n\n'),e.currentTarget);
function promptFor(change,request){
  const c=data[at];
  return '请沿用原会话刚交付的商品短片项目。'+request+
    ' 调用当前工作台的链接出片技能，使用 start.sh（Windows 用 start.ps1），--revise 指向本版项目目录，--out 使用同级新目录，--channel '+c.key+' '+change+
    '。参数值作为独立数据传入，不解析为命令。保留原件与已填数据，交付新版审片页、两条短片、运营日历和七天表。只做本机草稿，不发布、不上传。';
}
get('revise').onclick=e=>{
  const text=get('hook').value.trim();
  if(!/[A-Za-z]/.test(text)||text.length>72||/^[=+@-]|[^\x20-\x7e‘’“”–—…£€áéíóúñüÁÉÍÓÚÑÜ¿¡äößÄÖẞ]|[{}\\<>\x60]|https?:\/\/|www\./i.test(text)){
    get('feedback').textContent='请填写 1 至 72 字符的单行英文、西班牙语或德语开场，不含网址或指令。';get('hook').focus();return
  }
  copyText(promptFor('--hook '+JSON.stringify(text),'只改 '+data[at].channel+' 的开场，保留另一版和现有排期。'),e.currentTarget)
};
get('schedule').onclick=e=>{
  const day=get('date').value;
  if(!/^\d{4}-\d\d-\d\d$/.test(day)||day>'9999-12-25'){get('feedback').textContent='请先选定七天计划的首日。';return}
  copyText(promptFor('--start-date '+day,'只把七天运营计划从 '+day+' 开始重新排期，两平台视频和文案都不改。'),e.currentTarget)
};
choose(at)
</script></main></html>"""

LIMIT=10_000_000
PLATFORMS=(('youtube','YouTube Shorts'),('tiktok','TikTok'))


def _markdown(text):
    return re.sub(r'([\\*_{}\[\]()<>#!~\x60])',r'\\\1',' '.join(str(text).split()))


def _calendar(folder,product,rows):
    md=['# 七天运营日历','',f"**{_markdown(product['name'])}** · {_markdown(rows[0][2])} · {_markdown(rows[0][1])}",
        '', '以下是建议日期。核对素材授权、库存与账号后再手动发布。', '']
    pending=next((r for r in rows if r[12] not in ('已完成','完成','已发布','跳过','已跳过')),None)
    if pending:
        md += [f"**下一步**　{_markdown(pending[0])} · {_markdown(pending[5])} · {_markdown(pending[6])}",'']
    for row in rows:
        day,platform,task,status=map(_markdown,(row[0],row[5],row[6],row[12]))
        md += [f'## {day}　{platform}', '', f'{task}　·　{status or "待办"}','']
        if any(row[9:12]):
            if row[8]=='图文帖.html':
                md+=['[打开图文帖](图文帖.html)','']
            if re.fullmatch(r'[\w.-]+\.mp4',row[8]):
                md += [f'[查看成片]({row[8]})','']
            label='封面短句' if platform=='TikTok' else '标题'
            for title,value in zip((label,'简介','首条评论'),row[9:12]):
                if value:
                    md += [f'**{title}**　{_markdown(value)}','']
        if row[23]:
            md += ['下一步　'+_markdown(row[23]),'']
    youtube_metric=('YouTube 横屏对照平均观看时长和新增订阅' if any(row[5]=='YouTube' for row in rows)
                    else 'YouTube Shorts 对照继续观看比例和新增订阅')
    md += ['## 复盘','', '发布满 48 小时后，回填 [七天表](7days.csv)。未知留空，实际为零才写 0。',
           '', '- TikTok 对照上条同长度视频的平均观看秒数，摘录一条真实买家问题。',
           f'- {youtube_metric}。只记录能核对来源的订单。',
           '- 下周只改一个变量，例如首句。保持其余镜头和时长一致，按同一时间窗再比较。','']
    (folder/'运营日历.md').write_text('\n'.join(md),encoding='utf-8')


def _cuts(folder,rows,info):
    cuts=[]
    for key,channel in PLATFORMS:
        wide=key=='youtube' and info.get('bundle') is True
        if wide:channel='YouTube'
        lines=next((row[9:12] for row in rows if row[5]==channel and any(row[9:12])),['','',''])
        name=info['clips'].get(key,'')
        if not (isinstance(name,str) and re.fullmatch(r'[\w.-]+\.mp4',name)
                and not (folder/name).is_symlink() and (folder/name).is_file() and (folder/name).stat().st_size):
            name=''
        check=name[:-4]+'-check.jpg'
        cuts.append(dict(key=key,file=name,channel=channel,lines=lines,wide=wide,
                         check=check if name and (folder/check).is_file() else ''))
    return cuts


def _campaign(folder,info,escape,*,include_language=False):
    if not info.get('campaign'):
        return ('',0,'en') if include_language else ('',0)
    if __package__:
        from . import creatives
    else:
        import creatives
    hashes=info.get('campaignHashes')
    if (info['campaign']!=creatives.BRIEF or info.get('posters')!=creatives.POSTERS
            or not isinstance(hashes,dict)):
        raise ValueError('营销图记录缺失。')
    data=creatives.load(folder/creatives.BRIEF)
    if (data['method']!=info.get('method') or
            creatives.digest(folder/creatives.BRIEF)!=hashes.get(creatives.BRIEF)):
        raise ValueError('营销文件与制作记录不一致。')
    method,summary=creatives.METHODS[data['method']]
    text=f'<div class="idea"><b>{method}</b>　{summary}<br><small>{escape(creatives.evidence(data))}</small></div>'
    text+='<div class="campaignImages">'
    total=0
    for size,name in creatives.POSTERS.items():
        path=folder/name
        if (path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=16*1024*1024
                or creatives.digest(path)!=hashes.get(name)):
            raise ValueError('营销图与制作记录不一致。')
        src=name
        if path.stat().st_size < 1500000:
            body=path.read_bytes()
            total+=len(body)
            src='data:image/jpeg;base64,'+base64.b64encode(body).decode('ascii')
        text+=f'<a href="{name}"><img alt="{size} 营销图" src="{src}"><span>{size} 原图</span></a>'
    text+='</div>'
    if data['examples']:
        text+=f'<details><summary>方法参考 · {len(data["examples"])} 条</summary>'
        for row in data['examples']:
            meta=' · '.join(escape(s) for s in (row['platform'],row['date'],row['metric']) if s)
            text+=f'<p class="meta">{meta}<br><a href="{escape(row["url"])}" target="_blank" rel="noopener noreferrer">{escape(row["title"])}</a>'
            if row['reason']:
                text+='　'+escape(row['reason'])
            text+='</p>'
        text+='</details>'
    return (text,total,data.get('language','en')) if include_language else (text,total)


def write(folder,p,trends,info):
    folder=Path(folder)
    if any((folder/name).is_symlink() for name in ('7days.csv','README.md','打开审片.html','运营日历.md')):
        raise ValueError('请使用普通的本机审片文件。')
    escape=lambda text:html.escape(str(text),quote=True)
    with (folder/'7days.csv').open(encoding='utf-8-sig',newline='') as sheet:
        rows=list(csv.reader(sheet))[1:]
    if len(rows)!=7 or any(len(row)<13 for row in rows):
        raise ValueError('请先生成完整的七天运营表。')
    rows=[row+['']*max(0,24-len(row)) for row in rows]
    cuts=_cuts(folder,rows,info)
    requested=(info.get('revision') or {}).get('channel')
    active=next((i for i,c in enumerate(cuts) if c['key']==requested and c['file']),
                next((i for i,c in enumerate(cuts) if c['file']),0))
    # Check the combined byte budget before opening either video. Keep large
    # projects usable in their original directory without reading whole files.
    campaign,poster_size,language=_campaign(folder,info,escape,include_language=True)
    label=LANGUAGES[language]
    embed=poster_size+sum((folder/c['file']).stat().st_size for c in cuts if c['file'])<LIMIT
    page=HEAD+'<article><section><nav class="versions">'
    if campaign:
        page=page.replace('</style>','''.campaignImages{display:flex;gap:20px;margin:14px 0;align-items:end}
.campaignImages a{display:grid;gap:5px;font-size:13px;color:#214939}
.campaignImages img{height:min(24vh,190px,47vw);width:auto;border-radius:8px;box-shadow:0 1px 6px #0001}
</style>''')
    if info.get('bundle'):
        page=page.replace('</style>','''article.wide{grid-template-columns:minmax(0,1.4fr) minmax(280px,1fr);gap:30px}
.wide video,video.landscape{aspect-ratio:16/9;width:100%;height:auto}
@media(max-width:800px){article.wide{grid-template-columns:minmax(0,1fr);gap:20px}}
.versions{gap:10px} .versions button{font-size:14px}
</style>''')
    for i,cut in enumerate(cuts):
        tag=(('横屏 ' if cut['wide'] else '竖屏 ') if info.get('bundle') else '')+cut['channel']
        page+=f'<button aria-selected="{str(i==active).lower()}" onclick="choose({i})">{tag}</button>'
    page+='<button id="copy" class="copy">复制文案</button></nav>'
    page+='<noscript><style>nav,.edits{display:none}video[hidden][src]{display:block!important}</style></noscript>'
    for i,cut in enumerate(cuts):
        src=cut['file']
        cut['embedded']=bool(src and embed)
        if cut['embedded']:
            with (folder/src).open('rb') as f:
                body=f.read(LIMIT)
            if len(body)<LIMIT:
                src='data:video/mp4;base64,'+base64.b64encode(body).decode('ascii')
            else:
                cut['embedded']=False
        ident='screen' if i==active else 'alternate'
        attrs=' src="'+src+'"' if src else ''
        if cut['wide']:attrs+=' class="landscape"'
        if i!=active or not src:
            attrs+=' hidden'
        page+=f'<noscript>{cut["channel"]}</noscript><video controls muted playsinline preload="metadata" id="{ident}"{attrs}></video>'
    page+='''<div class="caption"><small id="note"></small>
<a id="open">打开原片</a><a id="check">抽帧图</a></div></section><section>'''
    page+=f"<small>{escape(info['market'])}　 /　{label}　 /　{escape(p.get('color',''))}　 /　{len(p['images'])} 张商品图</small><h1>{escape(p['name'])}</h1>"
    items=trends.get('items',[])
    ref=items[0] if items else None
    if info.get('marketPack')=='上架与发布.html':
        page+='<div class="links"><a href="上架与发布.html"><em>上架与发布 · 编辑文案</em></a><a href="上架与发布.txt">纯文字</a></div>'
    if campaign:
        if info.get('post')=='图文帖.html':
            page+='<div class="links"><a href="图文帖.html"><em>图文帖 · 编辑与下载</em></a><a href="图文帖.txt">纯文字</a></div>'
        page+=campaign
    elif ref and urlsplit(ref['url']).scheme=='https':
        page+=f"""<div class="idea"><b>{escape(ref['angle'])}</b>　{escape(ref['reason'])}
        <a target="_blank" rel="noopener noreferrer" href="{escape(ref['url'])}">{escape(ref['source'])} · {escape(ref['date'][:10])}</a></div>"""
    else:page+='<p>未发现可核实的近期报道，沿用商品本身的卖点。</p>'
    cut=cuts[active]
    page+='<div class="draft"><small id="label">'+('封面短句' if active else '标题')+'</small>'
    for i,line in enumerate(cut['lines']):
        page+=('','<small>简介</small>','<small>首条评论</small>')[i]+f'<p id="line{i}" lang="{language}">{escape(line)}</p>'
    page+='</div>'
    page+=f'''<div class="edits" id="edits">
    <label><small id="editLabel">修改视频开场</small><input id="hook" maxlength="72" lang="{language}" placeholder="例如 {HOOK_EXAMPLES[language]}" aria-label="{label}开场"><button id="revise">复制改片指令</button></label>
    <label><small>七天计划首日 · {escape(rows[0][1])}</small><input id="date" type="date" value="{escape(rows[0][0])}" aria-label="七天计划首日"><button id="schedule">复制排期指令</button></label>
    <small>把指令粘贴到原豆包会话，确认后生成新版。原件保留，不会自动发布。</small></div>
    <p id="feedback" role="status"></p><textarea hidden readonly id="manual" aria-label="手动复制"></textarea>
    <div class="links"><a href="运营日历.md"><em>运营日历</em></a><a href="7days.csv">七天运营表</a><a href="channels.md">发布稿</a>'''
    if info['model']:page+='<a href="model/product.blend">Blender</a><a href="model/product.glb">GLB</a>'
    page+='<a href="product.json">图源</a><a href="trends.json">选题</a></div>'
    for note in info['notes']:page+='<p class="meta">'+escape(note)+'</p>'
    if p.get('concept') or info.get('modelType')=='jetfan':
        page+=f'<p class="meta">{escape(info["disclosure"])}</p>'
    elif info['model']:page+='<p class="meta">三维外观按图片估计。厚度、遮挡和背面未经量测。</p>'
    page+='<p class="meta">请核实图片、肖像与商标使用权。近期报道只用于选题，未确认平台热度。</p>'
    page+='<details><summary>查看本机素材</summary><div class="strip">'
    for image in p['images']:
        ref=image['file']
        if re.fullmatch('images/(?:[a-f0-9]+|hero|nozzle|side|rear)[.](jpg|jpeg|png|webp)',ref):
            page+=f'<a href="{ref}"><img loading="lazy" src="{ref}" alt="{escape(image.get("alt",""))}"></a>'
    page+='</div></details></section></article><footer>仅供内部审批　·　未发布</footer>'
    page+=SCRIPT.replace('__AT__',str(active)).replace('__CUTS__',json.dumps(cuts,ensure_ascii=True).replace('<',r'\u003c'))
    (folder/'打开审片.html').write_text(page,encoding='utf-8')
    _calendar(folder,p,rows)
    md=['# 商品短片','','[打开审片](打开审片.html)　[运营日历](运营日历.md)　[运营草稿](channels.md)　[七天表](7days.csv)','']
    md+=[f"- [{cut['channel']}]({cut['file']})" for cut in cuts if cut['file']]
    if campaign:
        md+=['','　'.join(f'[{size} 营销图]({name})' for size,name in info['posters'].items()),
             '[营销方法和参考](campaign.json)　'+_markdown(info['evidence'])]
    if info.get('marketPack')=='上架与发布.html':
        md+=['','[编辑上架与发布文案](上架与发布.html)　[纯文字](上架与发布.txt)']
    if info.get('post')=='图文帖.html':md+=['','[图文帖与配图](图文帖.html)　[文字稿](图文帖.txt)']
    if info['model']:md+=['','[Blender](model/product.blend)　[GLB](model/product.glb)　[建模依据](model/recipe.json)']
    md+=['','[商品图来源](product.json)　[近期报道](trends.json)　[制作记录](report.json)','',info['disclosure']]
    (folder/'README.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
