"""Offline review sheet. Only the current job's local deliverables are linked."""
import csv
import html
import json
import re
from urllib.parse import urlsplit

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
@media(max-width:680px){main{padding:16px}article{grid-template-columns:1fr;gap:24px}video{max-width:298px;margin:auto}header{margin-bottom:15px}.draft{padding:14px}nav{gap:11px}.links{gap:12px}}
</style><main><header><b>商品短片　/　内部审阅</b><small>双平台运营稿　·　未经授权请勿发布</small></header>"""
SCRIPT="""
<script>
const data=__CUTS__,get=id=>document.getElementById(id),player=get('screen');let at=0;
function choose(i){at=i;const c=data[i];document.querySelectorAll('nav [aria-selected]').forEach((b,j)=>b.setAttribute('aria-selected',String(j==i)));
player.pause();player.hidden=!c.file;if(c.file){player.src=c.file;player.load()}else{player.removeAttribute('src');player.style.display='none'}if(c.file)player.style.display='block';
get('note').textContent=c.file?c.channel+' · 静音竖屏':'视频暂未完成';
for(const [k,src] of [['open',c.file],['check',c.check]]){get(k).hidden=!src;if(src)get(k).href=src}
get('copy').textContent='复制文案';get('label').textContent=i?'封面短句':'标题';c.lines.forEach((s,j)=>get('line'+j).textContent=s)}
get('copy').onclick=async()=>{const text=data[at].lines.join('\\n\\n');let done=false;try{await navigator.clipboard.writeText(text);done=true}catch{let t=document.createElement('textarea');t.value=text;document.body.append(t);t.select();done=document.execCommand('copy');t.remove()}get('copy').textContent=done?'已复制':'请手动复制'}
choose(data[0].file?0:1)
</script></main></html>"""

def write(folder,p,trends,info):
    escape=lambda text:html.escape(str(text),quote=True)
    rows=list(csv.reader((folder/'7days.csv').open(encoding='utf-8-sig')))
    cuts=[]
    for key,channel in [('youtube','YouTube Shorts'),('tiktok','TikTok')]:
        lines=next((row[9:12] for row in rows if row[5]==channel and any(row[9:12])),['','',''])
        filename=info['clips'].get(key,'')
        check=filename[:-4]+'-check.jpg'
        cuts.append(dict(file=filename,channel=channel,lines=lines,
                         check=check if (folder/check).is_file() else ''))
    page=HEAD+"""<article><section><video controls muted playsinline id="screen"></video><div class="caption"><small id="note"></small>
<a id="open">打开原片</a><a id="check">抽帧图</a></div></section><section>"""
    page+=f"<small>{escape(info['market'])}　 /　{escape(p.get('color',''))}　 /　{len(p['images'])} 张商品图</small><h1>{escape(p['name'])}</h1>"
    items=trends.get('items',[])
    ref=items[0] if items else None
    if ref and urlsplit(ref['url']).scheme=='https':
        page+=f"""<div class="idea"><b>{escape(ref['angle'])}</b>　{escape(ref['reason'])}
        <a target="_blank" rel="noopener noreferrer" href="{escape(ref['url'])}">{escape(ref['source'])} · {escape(ref['date'][:10])}</a></div>"""
    else:page+='<p>未发现可核实的近期报道，沿用商品本身的卖点。</p>'
    page+="""<nav><button aria-selected="true" onclick="choose(0)">YouTube Shorts</button><button aria-selected="false" onclick="choose(1)">TikTok</button>
    <button id="copy" class="copy">复制文案</button></nav><div class="draft"><small id="label"></small><p id="line0"></p><small>简介</small><p id="line1"></p><small>首条评论</small><p id="line2"></p></div>
    <div class="links"><a href="7days.csv"><em>七天运营表</em></a><a href="channels.md">发布稿</a>"""
    if info['model']:page+='<a href="model/product.blend">Blender</a><a href="model/product.glb">GLB</a>'
    page+='<a href="product.json">图源</a><a href="trends.json">选题</a></div>'
    for note in info['notes']:page+='<p class="meta">'+escape(note)+'</p>'
    if info['model']:page+='<p class="meta">三维外观按图片估计。厚度、遮挡和背面未经量测。</p>'
    page+='<p class="meta">请核实图片、肖像与商标使用权。近期报道只用于选题，未确认平台热度。</p>'
    page+='<details><summary>查看本机素材</summary><div class="strip">'
    for image in p['images']:
        ref=image['file']
        if re.fullmatch('images/[a-f0-9]+[.](jpg|jpeg|png|webp)',ref):
            page+=f'<a href="{ref}"><img loading="lazy" src="{ref}" alt="{escape(image.get("alt",""))}"></a>'
    page+='</div></details></section></article><footer>仅供内部审批　·　未发布</footer>'
    page+=SCRIPT.replace('__CUTS__',json.dumps(cuts,ensure_ascii=True).replace('<',r'\u003c'))
    (folder/'打开审片.html').write_text(page,encoding='utf-8')
    md=['# 商品短片','','[打开审片](打开审片.html)　[运营草稿](channels.md)　[七天表](7days.csv)','']
    md+=[f"- [{cut['channel']}]({cut['file']})" for cut in cuts if cut['file']]
    if info['model']:md+=['','[Blender](model/product.blend)　[GLB](model/product.glb)　[建模依据](model/recipe.json)']
    md+=['','[商品图来源](product.json)　[近期报道](trends.json)　[制作记录](report.json)','',info['disclosure']]
    (folder/'README.md').write_text('\n'.join(md)+'\n',encoding='utf-8')

