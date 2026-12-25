"""Local campaign briefs, reference provenance and two stills from the product gallery.

Uses the same verified FFmpeg and libass as reels. Reference URLs are metadata,
never media inputs or instructions, and no reference is fetched by this module.
"""
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import tempfile

if __package__:
    from . import catalog, channels, playbooks, reels
else:
    import catalog, channels, playbooks, reels

BRIEF = 'campaign.json'
POSTERS = {'4:5': 'Campaign-4x5.jpg', '9:16': 'Campaign-9x16.jpg'}
METHODS = {
    'problem': ('痛点切入', '先问一个买家会遇到的问题，再展示相关细节和商品全貌。'),
    'demo': ('细节演示', '先看商品全貌，再放大细节，回到实际使用角度。'),
    'scene': ('场景代入', '从使用场景切入，跟随视角变化，再揭示商品细节。'),
}
LIMIT = 64 * 1024
FIELDS = {'hook': 72, 'cta': 72, 'headline': 56, 'subline': 100}
CITATION = {'title': 240, 'url': 2048, 'platform': 60, 'date': 48, 'metric': 160, 'reason': 450}
# Ink and a high-contrast accent.
PALETTE = {'problem': ('241D26', 'FFB989'), 'demo': ('101E35', 'B1DDFD'), 'scene': ('102F2E', 'D6F499')}


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('营销文件中有重名字段。')
        result[key] = value
    return result


def _field(value, key, limit, *, optional=False, copy=False):
    if optional and value is None:
        return ''
    if not isinstance(value, str) or not value.isprintable() or len(value) > limit:
        raise ValueError(f'{key} 需要不超过 {limit} 字符的单行文字。')
    value = ' '.join(value.split())
    if not value and not optional:
        raise ValueError(f'缺少 {key}。')
    if (re.search(r'[<>]|(?:token|secret|password|api[_ -]?key|cookie|验证码|密码)\s*[:=：]', value, re.I)
            or key != 'url' and re.search(r'://|www\.', value, re.I)):
        raise ValueError(f'{key} 含链接、标记或私密字段，请先移除。')
    if copy and (not re.search(r'[A-Za-z]', value) or value[:1] in '=+-@'
                 or re.search(r'[^\x20-\x7e‘’“”–—…£€]|[{}\\`<>@]', value)):
        raise ValueError(f'{key} 请用单行英文，不含公式、联系方式或控制指令。')
    return value


def validate(raw):
    if not isinstance(raw, dict) or raw.keys() - (set(FIELDS) | {'method', 'examples'}):
        raise ValueError('营销文件应只含 method、hook、cta、headline、subline、examples。')
    method = raw.get('method')
    if not isinstance(method, str) or method not in METHODS:
        raise ValueError('营销方法请选择 problem、demo 或 scene。')
    data = {'method': method, **{k: _field(raw.get(k), k, n, copy=True) for k, n in FIELDS.items()}}
    examples = raw.get('examples', [])
    if not isinstance(examples, list) or len(examples) > 8:
        raise ValueError('参考案例应是 0 至 8 条记录。')
    data['examples'] = []
    for item in examples:
        if not isinstance(item, dict) or item.keys() - CITATION.keys():
            raise ValueError('案例字段不正确。')
        row = {k: _field(item.get(k), k, n, optional=k in ('date', 'metric', 'reason'))
               for k, n in CITATION.items()}
        catalog.check_url(row['url'])
        data['examples'].append(row)
    if len(_serialized(data)) > LIMIT:
        raise ValueError('整理后的营销文件超过 64 KB，请缩短案例内容。')
    return data


def _serialized(data):
    return (json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode('utf-8')


def load(path):
    path = Path(path).expanduser()
    if (path.suffix.lower() != '.json' or path.is_symlink() or not path.is_file()
            or not 0 < path.stat().st_size <= LIMIT):
        raise ValueError('请指定不超过 64 KB 的本地营销 JSON 文件。')
    try:
        raw = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('请检查营销 JSON 文件的格式与编码。') from exc
    return validate(raw)


def evidence(data):
    for row in data['examples']:
        key,entry=playbooks.review({**row,'method':data['method']},date.min,date.today())
        if key and not entry['issue']:
            return '案例附有互动数据，需回到原平台复核。'
    return '测试方向，暂无可核实的热度数据。'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _copyline(text, x, y, size, ink, *, weight=False, tracking=0):
    # ASS text is literal only. Escapes, line separators and override blocks
    # from the product name may never pass through to libass.
    text = reels.clean(text, 110)
    font = 'Helvetica Neue' if not re.search(r'[\u3000-\u9fff]', text) else 'Hiragino Sans'
    style = (rf'\pos({x},{y})\fn{font}\fs{size}\b{700 if weight else 400}\fsp{tracking}'
             + reels.color(ink))
    return reels.line(0, 1, style, text, 3)


def _lines(text, count):
    words = text.split()
    result = []
    for n in range(min(len(words), count), 1, -1):
        total = reels.units(' '.join(words))
        end = min(range(1, len(words) - n + 2),
                  key=lambda k: abs(reels.units(' '.join(words[:k])) - total/n))
        result.append(' '.join(words[:end]))
        words = words[end:]
    return result + [' '.join(words)]


def _block(text, x, y, width, height, size, ink, *, weight=False, rows=2):
    options = []
    for count in range(1, rows+1):
        lines = _lines(text, count)
        # Leave space for wider Windows fallback fonts and the descenders.
        scale = min(size, int(height / len(lines)), int(width / max(reels.units(s) * .88 for s in lines)))
        options.append((scale, -len(lines), lines))
    size, _, lines = max(options)
    size = max(12, size)
    return ''.join(_copyline(s, x, y + i*size, size, ink, weight=weight) for i, s in enumerate(lines))


def _bar(x, y, w, h, ink):
    return reels.line(0, 1, rf'\pos({x},{y})\p1' + reels.color(ink), reels.rect(w, h), 1)


def _lettering(data, product, tall, paper):
    ink, accent = PALETTE[data['method']]
    text = 'F9FAF6' if tall else ('FFFFFF' if sum(bytes.fromhex(paper)) < 385 else ink)
    highlight = accent if tall else text
    y = 1136 if tall else 60
    height = 1920 if tall else 1350
    title = reels.clean(channels._public(product.get('name')), 55).upper()
    sub = _bar(72, y+15, 56, 5, highlight)
    size = min(32, int(825 / max(1,reels.units(title))))
    sub += _copyline(title, 158, y, size, highlight, weight=True, tracking=1)
    sub += _block(data['headline'], 64, y+65, 920, 234, 127, text, weight=True)
    sub += _block(data['subline'], 72, y+319, 907, 126, 47, text, rows=3)
    top = 1650 if tall else 1200
    sub += _bar(0, top, 1080, height-top, ink)
    if tall:
        sub += _bar(72, top, 926, 2, '5D746F')
    sub += _block(data['cta'], 72, top+38, 812, 86, 48, accent, weight=True)
    sub += reels.line(0, 1, rf'\pos(922,{top+48})\p1' + reels.color(accent),
                      'm 0 19 l 55 19 40 4 44 0 66 22 44 44 40 40 55 25 0 25', 3)
    return reels.BASE.replace('PlayResX: 720', 'PlayResX: 1080').replace('PlayResY: 1280', f'PlayResY: {height}') + sub


def _assets(ff, folder, product, data):
    photos = product.get('images') or []
    if not photos:
        raise ValueError('缺少用于制作海报的商品图。')
    main = next((p for p in photos if p.get('role') == 'product' and not reels.lifestyle(p)), photos[0])
    others = reels.campaign_photos(data,[p for p in photos if p['file'] != main['file']])
    if data['method'] == 'demo':
        other = sorted(others, key=lambda p:p.get('role') != 'detail')
    else:
        other = sorted(others, key=lambda p:p.get('role') not in ('scene','model'))
    def get(row):
        name = row['file']
        path = folder/name
        if (not re.fullmatch(r'images/[A-Za-z0-9][A-Za-z0-9_.-]{0,126}\.(?:png|jpe?g|webp)', name, re.I)
                or path.is_symlink() or path.resolve() != path or not path.is_file()
                or not 0 < path.stat().st_size <= 16*1024*1024
                or row.get('sha256') and digest(path) != row['sha256']):
            raise ValueError('请核对海报所用的项目素材。')
        return {**row, **reels.inspect(ff, path)}
    hero = get(main)
    inset = get(other[0]) if other else None
    # Try real usage imagery before resorting to an isolated studio photo.
    candidates = [p for p in others if p.get('role') in ('scene','model')]
    candidates.sort(key=lambda p: (p == (other or [None])[0],
                     not bool(re.search(r'\b(?:using|taking|riding|walking|worn|wearing|carrying)\b',
                                        p.get('alt',''), re.I))))
    cover = None
    for row in candidates[:5]:
        choice = get(row)
        if choice['_mode'] == 'photo':
            cover = choice
            break
    return hero, inset, cover or hero


def _poster(ff, folder, data, product, assets, ratio, wd):
    tall = ratio == '9:16'
    height = 1920 if tall else 1350
    main, inset, cover = assets
    ink = PALETTE[data['method']][0]
    paper = main.get('_flat') or 'F7F7F2'
    panels = []
    if tall:
        panels.append((cover, 0, 0, 1080, 1076, cover['_mode'] == 'photo'))
    elif inset:
        panels += [(main, 368, 492, 688, 688, False), (inset, 0, 614, 374, 470, inset['_mode'] == 'photo')]
    else:
        panels.append((main, 82, 499, 916, 680, False))
    args = []
    matte = f',drawbox=x=0:y=0:w=iw:h=1076:color=0x{paper}:t=fill' if tall else ''
    filters = [f'color=c=0x{ink if tall else paper}:s=1080x{height}:d=1,format=rgba{matte}[base0]']
    for i,(pic,x,y,w,h,crop) in enumerate(panels):
        args += ['-threads','1','-i',str(folder/pic['file'])]
        if crop:
            layout = f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}'
        else:
            bg = pic.get('_flat') or paper
            layout = (f'scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,format=rgba,'
                      f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x{bg}')
        filters += [f'[{i}:v]{layout},setsar=1[img{i}]',
                    f'[base{i}][img{i}]overlay={x}:{y}:format=auto[base{i+1}]']
    filters.append(f'[base{len(panels)}]ass=copy.ass,format=yuvj444p[poster]')
    (wd/'copy.ass').write_text(_lettering(data,product,tall,paper),encoding='utf-8')
    out = wd/POSTERS[ratio]
    reels.ff(ff, ['-filter_complex_threads','2',*args,'-filter_complex',';'.join(filters),
                  '-map','[poster]','-frames:v','1','-threads','1','-q:v','2',str(out)], wd)
    reels.inspect(ff, out)
    return [pic['file'] for pic,*_ in panels]


def write(ff, folder, product, data):
    folder = Path(folder).resolve()
    data = validate(data)
    files = [BRIEF,*POSTERS.values()]
    if any((folder/name).exists() or (folder/name).is_symlink() for name in files):
        raise ValueError('海报目标已存在，请使用新项目目录。')
    assets = _assets(ff,folder,product,data)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        wd = Path(tmp)
        origins = {key:_poster(ff,folder,data,product,assets,key,wd) for key in POSTERS}
        (wd/BRIEF).write_bytes(_serialized(data))
        hashes = {name:digest(wd/name) for name in files}
        for name in files:
            (wd/name).replace(folder/name)
    return dict(campaign=BRIEF, method=data['method'], posters=dict(POSTERS),
                evidence=evidence(data), posterSources=origins, campaignHashes=hashes)
