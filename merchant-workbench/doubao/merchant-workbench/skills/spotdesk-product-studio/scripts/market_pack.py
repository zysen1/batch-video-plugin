"""Local, editable listing and social copy. Uses supplied product data, never a network source."""
from html import escape
from pathlib import Path
import re

PAGE = '上架与发布.html'
TEXT = '上架与发布.txt'
MARKETS = {'US': ('美国', 'en-US'), 'GB': ('英国', 'en-GB'),
           'DE': ('德国', 'de'), 'JP': ('日本', 'ja')}
LANGUAGES = {'en':'英文','es':'西班牙语','de':'德语','ja':'日语'}
LIMITS = {'title': 160, 'description': 1000, 'tiktok': 500, 'youtube': 1000, 'instagram': 700}
LISTS = {'bullets': (5, 240), 'keywords': (12, 60)}
PRIVATE = re.compile(r'[<>@{}\\`]|://|www\.|(?:secret|password|api[_ -]?key|cookie|token|验证码|密码)\s*[:=：]', re.I)


def _line(value, key, limit):
    if (not isinstance(value, str) or not value.isprintable() or len(value) > limit
            or PRIVATE.search(value) or value.lstrip().startswith(('=', '+', '-', '＝', '＋', '－', '＠'))):
        raise ValueError(f'listing.{key} 仅接受 {limit} 字以内的单行文案，请移除链接、联系方式和控制字符。')
    return ' '.join(value.split())


def normalize_listing(value):
    """Validate optional copy fields without imposing English on German or Japanese campaigns."""
    if value is None:
        return {}
    if not isinstance(value, dict) or value.keys() - LIMITS.keys() - LISTS.keys():
        raise ValueError('listing 支持 title、bullets、description、keywords、tiktok、youtube、instagram。')
    result = {}
    for key, raw in value.items():
        if key in LIMITS:
            text = _line(raw, key, LIMITS[key])
            if text:
                result[key] = text
            continue
        count, limit = LISTS[key]
        if not isinstance(raw, list) or len(raw) > count:
            raise ValueError(f'listing.{key} 需要最多 {count} 条文字组成的数组。')
        items = []
        seen = set()
        for item in raw:
            text = _line(item, key, limit)
            if text and text.casefold() not in seen:
                seen.add(text.casefold())
                items.append(text)
        if items:
            result[key] = items
    return result


def _fact(value):
    """Names and variant labels may have been read from a public product page."""
    if not isinstance(value, str) or not value.isprintable() or len(value) > 240 or PRIVATE.search(value):
        return ''
    value = ' '.join(value.split())
    if value.casefold() in {'n/a', 'none', 'unknown', 'null', 'unknown product', '未确认', '未知', '待核对商品图'}:
        return ''
    return value


def _join(*lines, sep='\n'):
    return sep.join(dict.fromkeys(x for x in lines if x))


def _content(product, campaign, market):
    listing = normalize_listing(campaign.get('listing'))
    country, language = MARKETS[market]
    explicit = campaign.get('language')
    if explicit is not None:
        if explicit not in ('en','es','de'):
            raise ValueError('上架语言请选择 en、es 或 de。')
        if language.split('-')[0] != explicit:
            language = explicit
    code = language.split('-')[0]
    english = code == 'en'
    local_copy = english or explicit in ('es','de')
    name = _fact(product.get('name'))
    color = _fact(product.get('color'))
    if color.startswith('#'):
        color = ''
    size = _fact(product.get('size'))
    dims = _fact(product.get('dimensions'))
    title = listing.get('title') or name
    options = [('Colour' if market == 'GB' else 'Color', color), ('Size', size), ('Dimensions', dims)]
    facts = [f'{key} · {val}' for key, val in options if val] if english else []
    hook, headline, detail, action = (_fact(campaign.get(k)) for k in ('hook', 'headline', 'subline', 'cta'))
    # The fallback is an invitation to look. It is not a product feature.
    if not local_copy or detail == 'Explore the details before you choose.':
        detail = ''
    if not local_copy:
        hook = headline = action = ''
    bullets = listing.get('bullets') or ([detail] if detail else []) + facts
    description = listing.get('description') or _join(detail, *bullets, sep='\n\n')
    lead = headline or title
    key_fact = detail or next(iter(bullets), '')
    if local_copy:
        tiktok = _join(hook or title, key_fact or title, sep='\n')
        youtube = _join(key_fact, *facts, action, sep='\n\n')
        instagram = _join(lead, key_fact or title, action or hook, sep='\n\n')
        video_title = _join(name or title, headline or hook, sep=' | ')
        if english and title and not hook and not key_fact:
            tiktok = _join(title, 'Which detail would you like to see up close?')
            youtube = action or 'What would you like to know before choosing this product?'
            instagram = _join(lead, action or 'Where would you use it?', sep='\n\n')
    else:
        tiktok = youtube = instagram = ''
        video_title = listing.get('title', '')
    # The body stays separate from internal instructions and publication checks.
    sections = [
        ('amazon', 'Amazon', '每行一个要点，先写最能帮助买家判断是否合适的信息。', [
            ('title', '商品标题', title),
            ('bullets', '商品要点', '\n'.join(bullets)),
            ('keywords', '搜索词候选', ', '.join(listing.get('keywords', []))),
        ]),
        ('store', '独立站', '首屏先讲商品能用在哪里，再补上挑选款式需要的细节。', [
            ('name', '商品页标题', title), ('description', '详情页正文', description),
        ]),
        ('tiktok', 'TikTok', '竖版视频用一句买家会问的问题开场，检查字幕与实际镜头是否一致。', [
            ('tiktok', '短视频配文', listing.get('tiktok', tiktok)),
        ]),
        ('youtube', 'YouTube', '标题点明商品，简介补充视频展示的细节。', [
            ('video_title', '视频标题', video_title), ('youtube', '视频简介', listing.get('youtube', youtube)),
        ]),
        ('instagram', 'Instagram', '优先选择一张信息流配图，文末留一个具体问题。', [
            ('instagram', '图片配文', listing.get('instagram', instagram)),
        ]),
    ]
    todo = []
    if product.get('concept'):
        todo.append('概念样机仅供内部打样。先核对量产实物与实测数据，再考虑上架。')
    elif product.get('simulation'):
        todo.append('演示为模拟画面。发布时保留模拟说明，实际效果以实测为准。')
    if re.search(r'\b(?:guaranteed|best[- ]selling|certified|number one|fastest|strongest)\b|100\s*%|#1\b|最強|保証|必ず|garantiert',
                 ' '.join(text for _, _, _, fields in sections for _, _, text in fields), re.I):
        todo.append('文案可能含排名、认证或保证用语。逐项核实证据，删去无法证实的承诺。')
    if not english:
        missing = [label for key, label in [('title', '标题'), ('bullets', '要点'), ('description', '详情'),
                                          ('tiktok', 'TikTok'), ('youtube', 'YouTube'), ('instagram', 'Instagram')]
                   if not listing.get(key)]
        if missing:
            todo.append(LANGUAGES[code] + '待本地化 · ' + '、'.join(missing))
    if not title:
        todo.append('补充准确的商品名和款式。')
    if not bullets:
        todo.append('补充至少一项能从实物或资料核对的卖点。')
    if not (size or dims):
        todo.append('资料中没有单列尺寸。按品类核对规格、适配范围和包装清单。')
    if not product.get('url'):
        todo.append('未提供商品链接。引导购买前先核对对应款式的落地页。')
    if not listing.get('keywords'):
        todo.append('搜索词留空。可从同款商品名和买家原话中选词。')
    todo.append('确认图片和视频使用权、当地售价、库存与发货时间。')
    if not english:
        todo.append('逐项复核当地语言、计量单位和货币。')
    return country, language, name or title or '待补商品名', sections, todo


def _plain(country, name, sections, todo):
    lines = [f'{name} · {country} · 内部草稿', '发布前核对', *todo]
    for _, label, _, fields in sections:
        lines.append('\n【' + label + '】')
        lines.extend(f'{field}\n{text}' for _, field, text in fields if text)
    return '\n\n'.join(lines) + '\n'


def _assets(folder, report):
    # Only use the known, local bundle outputs. Never interpolate a path from the report.
    candidates = [('tiktok', 'TikTok.mp4', '查看竖屏视频'), ('youtube', 'YouTube.mp4', '查看横屏视频'),
                  ('instagram', 'Campaign-4x5.jpg', '查看信息流图'), ('instagram', 'Campaign-9x16.jpg', '查看故事图')]
    clips = report.get('clips') or {}
    posters = report.get('posters') or {}
    links = {}
    for key, file, label in candidates:
        path = folder / file
        present = file in posters.values() if key == 'instagram' else clips.get(key) == file
        if present and not path.is_symlink() and path.is_file() and path.stat().st_size:
            links.setdefault(key, []).append(f'<a href="{file}" target="_blank" rel="noopener">{label} ↗</a>')
    return links


HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>上架与发布 · 待审草稿</title><style>
*{box-sizing:border-box}body{margin:0;color:#17352e;background:#f5f7f5;font:15px/1.55 system-ui,-apple-system,"PingFang SC",sans-serif}
main{max-width:1100px;margin:auto;padding:32px clamp(16px,4vw,52px)}
header,.line,nav,.media{display:flex;align-items:center;justify-content:space-between;gap:8px 16px;flex-wrap:wrap}
b{font-weight:650}button,a{color:#08685a;text-underline-offset:4px;font-size:14px;font-weight:600;cursor:pointer}
button{border:0;border-radius:8px;background:#eaf5ef;padding:7px 13px}
button:hover,nav a:hover{color:#054336;background:#d3eadd}button:disabled{cursor:default;opacity:.55}
button:focus-visible,a:focus-visible,textarea:focus-visible{outline:3px solid #679aa4;outline-offset:2px}
#save{background:#086553;color:white;padding:11px 18px}#save:hover{background:#064537}
small,p,output,li{font-size:13px;color:#52675f;overflow-wrap:anywhere}p{margin:7px 0}
h1{font-size:clamp(23px,3vw,34px);line-height:1.25;margin:7px 0;letter-spacing:-.03em;overflow-wrap:anywhere}
h2{font-size:18px;margin:0}nav{justify-content:flex-start;gap:2px 8px;border-bottom:1px solid #cddbd4;margin:20px 0}
nav a{padding:10px;text-decoration:none;border-bottom:3px solid transparent}
nav a[aria-current]{color:#153931;border-color:#08705d}
.layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(200px,27%);gap:28px;align-items:start}
section{background:white;border:1px solid #d8e2de;border-radius:16px;padding:clamp(15px,2.2vw,26px);margin-bottom:16px}
.field{margin-top:20px}.field label{font-weight:650}textarea{display:block;width:100%;padding:11px 13px;margin-top:8px;
 font-family:inherit;font-size:16px;line-height:1.55;border:1px solid #bfcdc5;border-radius:8px;resize:vertical;color:inherit}
textarea::placeholder{color:#798b84}.field button{padding:5px 12px;font-size:13px}
.media{margin-top:15px;justify-content:flex-start}aside{padding:13px 0;border-top:2px solid #739c8e}
ul{margin:14px 0;padding-left:18px}li{margin:0 0 12px}li::marker{color:#12816b}
aside p{border-top:1px solid #d7e1db;padding-top:14px}output{display:block;color:#105d47;min-height:22px}
@media(max-width:720px){.layout{grid-template-columns:1fr;gap:2px}main{padding:18px 14px}nav{gap:2px 6px}
 nav a{font-size:13px;padding:8px 4px}aside{padding:14px 5px}}
</style></head><body><main>"""


SCRIPT = r"""<script>
const buttons=Array.from(document.querySelectorAll('nav a'));
const panels=Array.from(document.querySelectorAll('section'));
const statusLine=document.querySelector('output');
function choose(current){
  buttons.forEach((link,i)=>{
    panels[i].hidden=i!==current;
    if(i===current)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
}
buttons.forEach((link,i)=>link.addEventListener('click',e=>{e.preventDefault();choose(i)}));
choose(0);
for(const field of document.querySelectorAll('.field')){
  const input=field.querySelector('textarea'),button=field.querySelector('button');
  function update(){
    button.disabled=!input.value.trim();
    field.querySelector('small').textContent=Array.from(input.value).length+' 字符';
    statusLine.textContent='';
  }
  input.addEventListener('input',update);update();
  button.onclick=async()=>{
    try{await navigator.clipboard.writeText(input.value);statusLine.textContent='已复制'+field.querySelector('label').textContent}
    catch{input.focus();input.select();statusLine.textContent='已选中文字，请按 ⌘C 或 Ctrl+C'}
  };
}
document.getElementById('save').onclick=()=>{
  const lines=[document.querySelector('h1').textContent+' · '+document.getElementById('country').textContent+' · 内部草稿','发布前核对'];
  document.querySelectorAll('li').forEach(item=>lines.push(item.textContent));
  panels.forEach(panel=>{
    lines.push('\n【'+panel.querySelector('h2').textContent+'】');
    panel.querySelectorAll('.field').forEach(field=>{
      const value=field.querySelector('textarea').value.trim();
      if(value)lines.push(field.querySelector('label').textContent+'\n'+value);
    });
  });
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([lines.join('\n\n')+'\n'],{type:'text/plain;charset=utf-8'}));
  link.download='上架与发布-已编辑.txt';link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1500);
  statusLine.textContent='已请求下载所有渠道文案，请查看下载记录。';
};
</script></main></body></html>"""


def _page(country, language, name, sections, todo, media):
    html = [HEAD, '<header><div>上架与发布　/　<b id="country">'+country+'</b>　·　未发布',
            '<h1>'+escape(name)+'</h1></div><button id="save">下载全部文案 ↓</button></header>',
            '<p>按渠道编辑，逐项复制。修改只保留在当前页，关闭前请下载文字稿。</p>',
            '<output aria-live="polite"></output><nav aria-label="文案渠道">']
    html.extend(f'<a href="#{key}">{label}</a>' for key, label, _, _ in sections)
    html.append('</nav><div class="layout"><div>')
    for key, label, note, fields in sections:
        html.append(f'<section id="{key}"><h2>{label}</h2><p>{note}</p>')
        for ident, title, text in fields:
            rows = max(2, min(12, sum(len(line)//55+1 for line in text.splitlines())+1))
            field_id = 'copy-' + ident
            html.append(f'<div class="field"><div class="line"><label for="{field_id}">{title}</label>'
                        f'<div><small></small>　<button aria-label="复制{label}的{title}">复制</button></div></div>'
                        f'<textarea id="{field_id}" rows="{rows}" lang="{language}" spellcheck="true" '
                        f'placeholder="待补充{title}">{escape(text)}</textarea></div>')
        if media.get(key):
            html.append('<div class="media">'+''.join(media[key])+'</div>')
        html.append('</section>')
    html.append('</div><aside><h2>发布前核对</h2><ul>')
    html.extend('<li>'+escape(text)+'</li>' for text in todo)
    html.append('</ul><p>核对项来自原始资料。编辑文案不会修改商品档案、成片或排期。</p></aside></div>')
    return ''.join(html)+SCRIPT


def write(folder, product, report, campaign, market):
    """Write two review files. No clips or product link are required."""
    folder = Path(folder)
    if market not in MARKETS:
        raise ValueError('上架文案支持美国、英国、德国和日本市场。')
    page, text = folder / PAGE, folder / TEXT
    if folder.is_symlink() or any(p.is_symlink() or p.exists() for p in (page, text)):
        raise ValueError('上架文案已存在或路径无效，请另选一个新目录。')
    country, language, name, sections, todo = _content(product, campaign or {}, market)
    if (campaign or {}).get('language'):
        country += ' · ' + LANGUAGES[language.split('-')[0]]
    doc = _page(country, language, name, sections, todo, _assets(folder, report or {}))
    words = _plain(country, name, sections, todo)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for path, content in [(page, doc), (text, words)]:
        with path.open('x', encoding='utf-8') as f:
            f.write(content)
    return dict(marketPack=PAGE, marketCopy=TEXT)
