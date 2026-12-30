"""Prepare an offline review of supplied posts. No network access or platform-wide rankings."""
import argparse
import csv
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


ZONES = {'US': 'America/New_York', 'GB': 'Europe/London', 'DE': 'Europe/Berlin', 'JP': 'Asia/Tokyo'}
STYLES = {
    'problem': ('痛点切入', '先拍使用时遇到的困难，再用同一视角展示商品怎样应对。避免编造前后差异。',
                'What gets in the way?', 'Start with the challenge'),
    'demo': ('细节演示', '先拍商品全貌，放大关键操作，再回到实际使用角度。只展示实物可验证的结果。',
             'How does it work?', 'A closer look'),
    'scene': ('场景代入', '先交代使用地点和任务，再让商品自然入镜。用一个细节说明它在这一步的用途。',
              'Where would you use it?', 'In the moment'),
}
LIMITS = {'hook': 72, 'cta': 72, 'headline': 56, 'subline': 100}
SEARCH = {
    'TikTok': 'https://www.tiktok.com/search?q=',
    'YouTube': 'https://www.youtube.com/results?search_query=',
    'Instagram': 'https://www.instagram.com/explore/search/keyword/?q=',
    'Facebook': 'https://www.facebook.com/search/posts/?q=',
    'Pinterest': 'https://www.pinterest.com/search/pins/?q=',
    'Reddit': 'https://www.reddit.com/search/?q=',
}
DEFAULT_PLATFORMS = ['TikTok', 'YouTube', 'Instagram']
PLATFORMS = {name.lower(): name for name in SEARCH}
PLATFORMS.update(youtubeshorts='YouTube', instagramreels='Instagram')
# Each creative suggestion is a test plan, not an observed result or product claim.
TESTS = {
    'TikTok': '把「{}」的使用难题拍成两秒开场，再接同一段实物演示。只替换开场，先对比留存，再看商品页点击率。',
    'YouTube': '把买家挑选「{}」时最犹豫的一点写进标题，用近景回答。片尾邀请查看规格，跟踪商品页访问。',
    'Instagram': '用「{}」的使用场景和细节特写各做一版封面，正文引导查看主页商品信息，比较收藏和主页访问。',
    'Facebook': '围绕「{}」的一项选购疑问，发布一组实拍图解。邀请买家留言说明用途，记录具体询价数量。',
    'Pinterest': '把「{}」的选购步骤排成竖版图解，标题写明用途。链接到对应款式的详情页，比较收藏和出站点击。',
    'Reddit': '从讨论中摘出一个与「{}」有关的购买顾虑，写进商品页问答，观察同类咨询是否减少。遵守社区规则，勿群发推广。',
}
# Match the printed counter exactly. A bare number could instead be a price,
# duration, follower count or year. Keep plays, views, reactions and votes distinct.
METRICS = {
    '观看': r'views?|Aufrufe|次?观看|次?浏览|观看次数|回視聴|視聴回数',
    '播放': r'plays?|次?播放|播放量|回再生',
    '点赞': r'likes?|Gefällt mir|点赞数?|个?赞|いいね',
    '评论': r'comments?|Kommentare|条?评论|コメント',
    '分享': r'shares?|次?分享|シェア',
    '收藏': r'saves?|次?收藏|次?保存|保存数',
    '转存': r'repins?',
    '心情回应': r'reactions?|次?回应',
    '赞成票': r'upvotes?|赞成票',
    '投票': r'votes?',
    '积分': r'points?|pts|积分',
}
UNITS = {
    'TikTok': ('观看','播放','点赞','评论','分享','收藏'),
    'YouTube': ('观看','播放','点赞','评论','分享'),
    'Instagram': ('观看','播放','点赞','评论','分享','收藏'),
    'Facebook': ('观看','播放','点赞','评论','分享','心情回应'),
    'Pinterest': ('观看','播放','点赞','评论','分享','收藏','转存','心情回应'),
    'Reddit': ('评论','赞成票','投票','积分','分享'),
}
NUMBER = (r'(?:[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3}|[1-9][0-9]{0,11}|'
          r'[1-9][0-9]{0,2}(?:\.[0-9]{1,2})?\s*(?:[KMB]|万|萬|億|亿))')
UNIT = '(?:'+'|'.join(METRICS.values())+')'
COUNTER = re.compile(rf'(?:({NUMBER})\s*({UNIT})|({UNIT})[ :：]+({NUMBER})(?:\s*[次回])?)', re.I | re.ASCII)
MULTIPLIERS = {'k':1000, 'm':10**6, 'b':10**9, '万':10000, '萬':10000, '億':10**8, '亿':10**8}
CONTEXT = re.compile(r'\b(?:ads?|advertisement|sponsored|promoted|paid (?:partnership|promotion)|press release|news|'
                     r'forecast|predicted|estimated|Ad Library|Anzeige|Werbung|Nachrichten)\b|'
                     r'在投|广告|赞助|报道|新闻|推算|估算|预计|ニュース|広告|スポンサー', re.I)
BAD = re.compile(r'[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]')
UNSAFE = re.compile(r'[<>]|://|www\.|(?:token|secret|password|api[_ -]?key|cookie|验证码|密码)\s*[:=：]', re.I)


def line(value, maximum):
    if not isinstance(value, str) or BAD.search(value) or len(value.strip()) > maximum:
        return ''
    text = ' '.join(value.split())
    return text if text.isprintable() and not UNSAFE.search(text) else ''


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('同一条记录含有重复字段。')
        obj[key] = value
    return obj


def copy_line(value, field):
    limit = LIMITS[field]
    text = line(value, limit)
    if (not re.search('[a-zA-Z]', text) or text[0] in '=+-@' or
            re.search(r'[^\x20-\x7e‘’“”–—…£€áéíóúñüÁÉÍÓÚÑÜ¿¡äößÄÖẞ]|[{}\\`@]', text)):
        raise ValueError(f'{field} 请用 1–{limit} 字符的单行英文、西班牙语或德语，去掉网址、公式和特殊标记。')
    return text


def original(url, platform):
    """Only direct post URLs. Rebuild destinations from allowlisted host and ID."""
    if (not isinstance(url, str) or len(url) > 1500 or BAD.search(url)
            or re.search(r'[\s\\]', url) or not url.isascii()):
        return None
    try:
        parts = urlsplit(url)
        if parts.scheme != 'https' or parts.netloc.lower() != parts.hostname:
            return None
        params = parse_qs(parts.query, max_num_fields=32, keep_blank_values=True)
    except ValueError:
        return None
    if any(re.search(r'token|auth|pass|secret|sign|session|credential|^key$', k, re.I) for k in params):
        return None
    host = parts.hostname
    path = parts.path.removesuffix('/')
    if platform == 'YouTube':
        if host == 'youtu.be':
            video = path.removeprefix('/')
        elif host in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
            if path == '/watch' and len(params.get('v', [])) == 1:
                video = params['v'][0]
            elif path.startswith('/shorts/'):
                video = path[8:]
            else:
                return None
        else:
            return None
        if re.fullmatch(r'[A-Za-z0-9_-]{11}', video):
            return video, 'https://www.youtube.com/' + ('shorts/' if path.startswith('/shorts/') else 'watch?v=') + video
    if platform == 'TikTok' and host in ('tiktok.com', 'www.tiktok.com', 'm.tiktok.com'):
        match = re.fullmatch(r'/@[a-zA-Z0-9._]{1,32}/video/([1-9][0-9]{14,19})', path)
        if match:
            return match[1], 'https://www.tiktok.com' + path
    if platform == 'Instagram' and host in ('instagram.com', 'www.instagram.com'):
        match = re.fullmatch(r'/(reels?|p)/([a-zA-Z0-9_-]{5,32})', path)
        if match:
            code = match[2]
            return code, 'https://www.instagram.com/' + ('p/' if match[1] == 'p' else 'reel/') + code + '/'
    if platform == 'Facebook' and host in ('facebook.com','www.facebook.com','m.facebook.com'):
        base = 'https://www.facebook.com'
        post = r'(?:[1-9][0-9]{4,21}|pfbid[A-Za-z0-9]{12,128})'
        match = re.fullmatch(r'/([a-zA-Z0-9.]{1,80})/posts/('+post+r')',path)
        if match and match[1].lower() not in ('groups','events','people','login','share','search','redirect','.', '..'):
            return match[2], base+path
        video = re.fullmatch(r'/(?:reel|[a-zA-Z0-9]{1,80}/videos)/([1-9][0-9]{4,21})',path)
        if video:
            return video[1], base+path
        if path=='/watch' and len(params.get('v',[]))==1 and re.fullmatch(r'[1-9][0-9]{4,21}',params['v'][0]):
            return params['v'][0], base+'/watch/?v='+params['v'][0]
        if (path in ('/permalink.php','/story.php') and len(params.get('story_fbid',[]))==1
                and len(params.get('id',[]))==1 and re.fullmatch(post,params['story_fbid'][0])
                and re.fullmatch(r'[1-9][0-9]{4,21}',params['id'][0])):
            code = params['story_fbid'][0]
            return code, base+'/permalink.php?story_fbid='+code+'&id='+params['id'][0]
    if platform == 'Pinterest' and host.removeprefix('www.') in (
            'pinterest.com','pinterest.co.uk','pinterest.de','pinterest.jp'):
        pin = re.fullmatch(r'/pin/(?:[a-zA-Z0-9_-]{1,200}--)?([1-9][0-9]{4,21})',path)
        if pin:
            return pin[1], 'https://www.pinterest.com/pin/'+pin[1]+'/'
    if platform == 'Reddit' and host in ('reddit.com','www.reddit.com','old.reddit.com'):
        thread = re.fullmatch(r'/r/([a-zA-Z0-9_]{2,32})/comments/([a-z0-9]{4,12})(?:/[a-zA-Z0-9_-]{1,250})?',path)
        if thread:
            return thread[2], 'https://www.reddit.com/r/'+thread[1]+'/comments/'+thread[2]+'/'
    return None


def platform_name(value):
    return PLATFORMS.get(line(value,32).lower().replace(' ',''))


def counter(metric, platform):
    match = COUNTER.fullmatch(metric)
    if not match:
        return None
    amount = (match[1] or match[4]).replace(',','').replace(' ','').lower()
    kind = next((k for k in UNITS[platform]
                 if re.fullmatch(METRICS[k],match[2] or match[3],re.I | re.ASCII)), None)
    if not kind:
        return None
    scale = MULTIPLIERS.get(amount[-1])
    value = int(Decimal(amount[:-1])*scale) if scale else int(amount)
    return kind,value


def iso_day(value):
    try:
        day = date.fromisoformat(line(value,10))
    except ValueError:
        return None
    return day if day.isoformat()==value else None


def review(row, start, end, observed_on=None):
    if not isinstance(row, dict):
        return None, '字段不完整'
    platform = platform_name(row.get('platform'))
    target = original(row.get('url'), platform)
    if not target:
        return None, '非支持平台的公开原帖链接'
    published = iso_day(row.get('date'))
    if not published:
        return None, '日期无效'
    if not start <= published <= end:
        return None, '不在时间范围内'
    raw_day = row.get('observedOn',observed_on)
    observed = iso_day(raw_day)
    title = line(row.get('title'), 240)
    if not title:
        return None, '字段不完整'
    reason = line(row.get('reason'), 450)
    metric = line(row.get('metric'), 160)
    method = line(row.get('method'), 12)
    if method not in STYLES:
        # When the agent uses a descriptive English label, classify only clear demonstrations.
        raw = line(row.get('method'),64)
        if re.fullmatch(r'(?:[a-z]+[-_ ])*(?:demo|comparison|test|unboxing)',raw,re.I):
            method = 'demo'
    issue = ''
    count = counter(metric,platform)
    if (row.get('isAd',False) is not False or CONTEXT.search(' '.join((title,reason,metric)))):
        issue = ('商业关系、报道或估算需单独核对，未计入比较' if row.get('isAd',False) is False else
                 '广告、供样或带货参考，未计入比较')
    elif not reason or method not in STYLES:
        issue = '缺少迁移理由或创意方法'
    elif not metric:
        issue = '缺少原帖公开计数'
    elif not count:
        issue = '缺少适用于该平台的单项公开计数'
    elif raw_day not in (None,'') and not (observed and published<=observed<=end):
        issue = '观察日无效、早于发布或晚于今天'
    example = dict(title=title, url=target[1], platform=platform, date=published.isoformat(), metric=metric, reason=reason)
    return (platform, target[0]), dict(example=example, method=method, issue=issue, count=count,
                                      observed=observed, action=line(row.get('action'),300))



def buyer_feedback(raw, start, end):
    """Keep product feedback independent from popularity metrics and merchant claims."""
    if __package__:
        from .catalog import check_url
    else:
        from catalog import check_url
    result, seen = [], set()
    if not isinstance(raw,list) or len(raw)>12:
        raise ValueError('feedback 为最多 12 条记录的数组。')
    for item in raw:
        if not isinstance(item,dict) or item.get('type') not in ('question','review'):
            continue
        when = iso_day(item.get('date'))
        if not when or not start <= when <= end:
            continue
        try:
            target = check_url(item.get('url'))
        except (TypeError, ValueError, UnicodeError):
            continue
        if not target.path.strip('/') or target.query and not (
                target.hostname in ('youtube.com','www.youtube.com','m.youtube.com') and
                target.path=='/watch' and re.fullmatch(r'v=[A-Za-z0-9_-]{11}',target.query)):
            continue
        key = (target.hostname.removeprefix('www.'),target.path.rstrip('/'),target.query)
        fields = [line(item.get(k),limit) for k,limit in
                  [('product',120),('problem',240),('improvement',240),('validation',240)]]
        if key in seen or not all(fields) or any('@' in v or v.startswith(('=','+','-','＝','＋','－','＠')) for v in fields):
            continue
        seen.add(key)
        result.append(('使用差评' if item['type']=='review' else '购买疑问',*fields,when.isoformat(),item['url']))
    return sorted(result,key=lambda r:r[0]!='使用差评')


def feedback_section(result):
    rows=result['feedback']
    title='<section id="feedback"><h2>买家反馈与商品改进</h2>'
    if not rows:
        return title+'<p>本期没有符合条件的差评或购买疑问。请补充带日期的评价原文链接，或记录一次真实买家访谈。</p></section>'
    parts=[title,'<p>逐条核对原文后再立项。每个链接只取一项，样本数不能推算投诉率。以下改进和验证均为建议。</p>']
    for kind,product,problem,idea,test,when,url in rows:
        parts.append(f'<article><small>{kind} · {escape(product)} · {when}</small>'
                     f'<h3>{escape(problem)}</h3><p><b>建议改进　</b>{escape(idea)}</p>'
                     f'<p><b>验证办法　</b>{escape(test)}</p>'
                     f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">复核原文 ↗</a></article>')
    return ''.join(parts)+'</section>'


def analyze(data, today=None):
    if not isinstance(data, dict):
        raise ValueError('输入应是单个商品的 JSON 对象。')
    product = line(data.get('product'), 180)
    market = line(data.get('market'), 2).upper()
    days = data.get('days', 30)
    choice = data.get('method', 'auto')
    rows = data.get('examples', [])
    if not product or market not in ZONES:
        raise ValueError('请提供商品名和市场 US、GB、DE 或 JP。')
    if type(days) is not int or days not in (7, 30, 90) or choice not in ('auto', *STYLES):
        raise ValueError('周期限 7、30 或 90 天，方法限 auto、problem、demo 或 scene。')
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError('examples 应是最多 100 条的数组。没有原帖时留空数组。')
    requested = data.get('platforms',DEFAULT_PLATFORMS)
    if (not isinstance(requested,list) or not 1<=len(requested)<=len(SEARCH)
            or not all(platform_name(value) for value in requested)):
        raise ValueError('platforms 应为 1 至 6 个支持的平台名称。')
    platforms = list(dict.fromkeys(map(platform_name,requested)))
    term = line(data.get('searchTerm'),120)
    if data.get('searchTerm') not in (None,'') and not (
            re.fullmatch(r"[a-zA-Z0-9 &+.,'()/-]+",term) and re.search('[a-zA-Z]',term)):
        raise ValueError('searchTerm 请提供 120 字符以内的英文商品关键词。')
    zone = ZONES[market]
    if today is None:
        try:
            today = datetime.now(ZoneInfo(zone)).date()
        except ZoneInfoNotFoundError:
            zone, today = 'UTC', datetime.now(timezone.utc).date()
    first = today - timedelta(days=days-1)
    seen, rejected = {}, Counter()
    for row in rows:
        key, entry = review(row, first, today, data.get('observedOn'))
        if not key:
            rejected[entry] += 1
        elif key[0] not in platforms:
            rejected['未选择的平台'] += 1
        elif key in seen:
            rejected['重复原帖'] += 1
            old = seen[key]
            if (old['observed']!=entry['observed'] or
                    any(old['example'][k] != entry['example'][k] for k in ('date', 'metric'))):
                old['issue'] = '同一原帖的日期或计数不一致'
            elif entry['issue'] and not old['issue']:
                old['issue'] = '同一原帖的材料有待核实'
        else:
            seen[key] = entry
    entries = list(seen.values())
    signals = [e for e in entries if not e['issue']]
    # Preserve the model's editorial order rather than comparing unlike units.
    method = choice if choice != 'auto' else (signals[0]['method'] if signals else 'demo')
    defaults = dict(hook=STYLES[method][2], cta='See the details.',
                    headline=STYLES[method][3], subline='Explore the details before you choose.')
    campaign = {'method': method}
    language = data.get('language','en')
    if language not in ('en','es','de'):
        raise ValueError('素材语言请选择 en、es 或 de。')
    if 'language' in data:
        campaign['language'] = language
    if language == 'es':
        defaults = dict(hook='¿Qué detalle te importa más?', cta='Descubre los detalles.',
                        headline='Una mirada de cerca', subline='Compara los detalles antes de elegir.')
    elif language == 'de':
        defaults = dict(hook='Worauf achtest du zuerst?', cta='Entdecke die Details.',
                        headline='Aus der Nähe', subline='Vergleiche die Details vor deiner Entscheidung.')
    for key, default in defaults.items():
        value = data.get(key)
        campaign[key] = copy_line(default if value in ('', None) else value, key)
    campaign['examples'] = [e['example'] for e in signals[:8]]
    if data.get('listing') is not None:
        if __package__:
            from .market_pack import normalize_listing
        else:
            from market_pack import normalize_listing
        listing=normalize_listing(data['listing'])
        if listing:
            campaign['listing']=listing
    return dict(product=product, market=market, zone=zone, first=first, today=today, days=days,
                rows=entries, rejected=rejected, campaign=campaign, platforms=platforms, searchTerm=term or product,
                feedback=buyer_feedback(data.get('feedback',[]), first, today))


def format_name(item):
    platform = item['platform']
    path = urlsplit(item['url']).path
    if platform == 'YouTube':
        return 'YouTube Shorts' if path.startswith('/shorts/') else 'YouTube 视频'
    if platform in ('Instagram','Facebook'):
        if path.startswith('/reel/'):
            return platform+' Reels'
        if '/videos/' in path or path.startswith('/watch/'):
            return platform+' 视频'
        return platform+' 帖子'
    return {'TikTok':'TikTok 视频','Pinterest':'Pinterest 图钉','Reddit':'Reddit 讨论'}[platform]


def comparisons(rows):
    """Group cumulative counts only within one format, unit and observation day."""
    groups, singles, pending = {}, [], []
    for entry in rows:
        if entry['issue']:
            pending.append(entry)
        elif not entry['observed']:
            singles.append(entry)
        else:
            key = format_name(entry['example']),entry['count'][0],entry['observed']
            groups.setdefault(key,[]).append(entry)
    ranked = {}
    for key, sample in groups.items():
        if len(sample)<2:
            singles.extend(sample)
        else:
            ranked[key] = sorted(sample,key=lambda entry: -entry['count'][1])
    return ranked,singles,pending


def card(entry, rank=None):
    item = {k: escape(v) for k, v in entry['example'].items()}
    label = STYLES[entry['method']][0] if entry['method'] in STYLES else '方向待选'
    observed = str(entry['observed']) if entry['observed'] else '未提供'
    issue = escape(entry['issue'])
    status = f'<p class="pending">{issue}</p>' if issue else ''
    place = f'<span class="place">{rank}</span>' if rank else ''
    action = ('<p><b>'+('可测试的拍法' if issue else '商品转化建议')+'</b>　'
              +escape(entry['action'])+'</p>') if entry['action'] else ''
    return f"""<article>
<div class="row"><strong>{place}{item['metric'] or '未提供可读计数'}</strong><small>{label}</small></div>
<h3><a target="_blank" rel="noopener noreferrer" href="{item['url']}">{item['title']} ↗</a></h3>
<small>{format_name(item)} · 发布 {item['date']} · 观察 {observed}</small>{status}
<p>{item['reason'] or '待补充与商品的关联。'}</p>{action}</article>"""


def channel(result, platform, rows):
    groups,singles,pending = comparisons(rows)
    query = quote(result['searchTerm'],safe='')
    search = SEARCH[platform]+query
    signals = len(rows)-len(pending)
    heading = ('可用信号 '+str(signals)+' 条' if signals else '尚无热度依据')+' · 待核 '+str(len(pending))+' 条'
    output = [f"""<section id="{platform}"><div class="row"><div><h2>{platform}</h2><small>{heading}</small></div>
<a class="search" href="{search}" target="_blank" rel="noopener noreferrer">搜索 {platform} ↗</a></div>"""]
    for (kind,unit,observed),sample in groups.items():
        output.append(f'<h3 class="label">{kind} · {unit}计数从高到低</h3>'
                      f'<small>{observed} 观察 · 仅比较本组 {len(sample)} 条原帖</small><div class="grid">')
        last = rank = None
        for position,entry in enumerate(sample,1):
            if entry['count'][1]!=last:
                last,rank = entry['count'][1],position
            output.append(card(entry,rank))
        output.append('</div>')
    if singles:
        output.append('<h3 class="label">单条参考 · 未排序</h3><small>缺少观察日或同组样本不足两条。</small>'
                      '<div class="grid">'+''.join(map(card,singles))+'</div>')
    if pending:
        output.append('<details><summary>待验证的参考 · '+str(len(pending))+' 条</summary><div class="grid">'
                      +''.join(map(card,pending))+'</div></details>')
    if not signals:
        output.append('<p>可用上方搜索入口补查。请核对原帖发布日期和可见计数，记录观察日，无法访问时留空。</p>')
    output.append('<p class="test"><b>建议试法</b>　'+TESTS[platform].format(escape(result['product']))+'</p></section>')
    return ''.join(output)


CSS = """
:root{color-scheme:light dark;--bg:#f5f7f6;--paper:white;--ink:#172b28;--soft:#516661;--edge:#dae4e0;--accent:#006e60;--amber:#91581b;--wash:#eaf5f1}
@media(prefers-color-scheme:dark){:root{--bg:#101c1a;--paper:#182825;--ink:#eef8f5;--soft:#aac4bd;--edge:#354b46;--accent:#78dfcf;--amber:#ffcc80;--wash:#193832}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1060px;margin:auto;padding:32px clamp(14px,4vw,40px) 52px}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,4vw,38px);margin:5px 0}h2{font-size:21px;line-height:1.25}
h3{font-size:17px;line-height:1.4;margin:9px 0 4px}a{color:inherit;text-decoration-color:var(--accent);text-underline-offset:4px}
p,small,dt,footer{color:var(--soft)}p{margin-top:8px}small,dt,footer{font-size:13px}
strong,b,a:hover{color:var(--accent)}.pending,summary{color:var(--amber);font-size:14px;font-weight:600}
summary{cursor:pointer;margin-top:16px}.label{font-size:15px;margin-top:20px}
article,section{border-radius:14px;background:var(--paper);padding:clamp(14px,2vw,22px);border:1px solid var(--edge)}
section{margin-top:16px;scroll-margin-top:12px}section:target{border-color:var(--accent)}
.grid,dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(305px,100%),1fr));gap:12px;margin:12px 0 0}
dl{padding-top:14px;border-top:1px solid var(--edge)}dd{font-weight:600;margin:2px 0}
nav,.row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}.row{justify-content:space-between}
nav{margin:18px 0 10px}nav a,.search{font-size:14px;font-weight:600;text-decoration:none;
border-radius:8px;padding:7px 12px;border:1px solid var(--edge);background:var(--paper)}
nav a:hover,.search,.test{background:var(--wash);color:var(--ink)}.search:hover{border-color:var(--accent)}
.test{border-radius:8px;margin-top:16px;padding:12px 15px}.place{display:inline-block;background:var(--wash);
padding:0 7px;border-radius:6px;margin-right:8px;font-variant-numeric:tabular-nums}
footer{margin-top:24px;border-top:1px solid var(--edge);padding-top:14px}
@media print{article,.test{break-inside:avoid}nav,.search{display:none}article a:after{display:block;content:attr(href);font-size:11px}}
"""


def page(result):
    campaign = result['campaign']
    product = escape(result['product'])
    method, direction, _, _ = STYLES[campaign['method']]
    by_platform = {name:[] for name in result['platforms']}
    for entry in result['rows']:
        by_platform[entry['example']['platform']].append(entry)
    pending = sum(bool(entry['issue']) for entry in result['rows'])
    total = len(result['rows'])
    signals = total-pending
    nav = ''.join(f'<a href="#{name}">{name}　{len(rows)}</a>' for name,rows in by_platform.items())
    sections = ''.join(channel(result,name,rows) for name,rows in by_platform.items())
    omitted = '，'.join(f'{reason} {n} 条' for reason,n in result['rejected'].items())
    imported = len(campaign['examples'])
    note = f'制作文件按输入顺序收录 {imported} 条信号。' if imported else '制作文件未附案例。'
    caution = '' if signals else '<p class="pending">尚无热度依据。以下为待测试的创意方向。</p>'
    draft = ''.join(f'<div><dt>{label}</dt><dd>{escape(campaign[k])}</dd></div>'
                    for k,label in zip(LIMITS,('前两秒','结尾引导','海报标题','海报副标题')))
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>海外营销案例 · {product}</title>
<style>{CSS}</style></head><body><main>
<strong>海外营销热点　/　{result['market']} · 近 {result['days']} 天</strong><h1>{product}</h1>
<small>发布范围 {result['first']} 至 {result['today']} · {result['zone']}　|　搜索词 {escape(result['searchTerm'])}</small>
<p><b>原帖信号 · {signals}</b>　待验证的参考 · {pending}　共 {total} 条去重样本</p>{caution}
<p>本页离线整理输入资料，未联网核对原文。点击标题复核来源。平台搜索只提供补查入口，结果需自行筛选时间和市场。</p>
<p>同平台、同形式、同指标、同一观察日有两条以上样本时，按所示累计计数排序。发布时间和曝光时长可能不同，简写数字按近似值处理。样本顺序不代表平台实时榜、增速或成交效果。</p>
<nav aria-label="按平台查看样本">{nav}<a href="#feedback">买家反馈 ↓</a><a href="#creative">制作建议 ↓</a></nav>
{feedback_section(result)}
{sections}
<section id="creative"><h2>本轮测试 · {method}</h2><p>{direction}</p>
<p>用自有或获授权的「{product}」素材制作两版，只换开场。保持渠道和观察期一致，对比留存与商品页点击率。</p>
<dl>{draft}</dl></section><footer>{note}{('已排除' + omitted + '。') if omitted else ''}
请在采用前核对发布日期、计数、市场相关性及素材授权。广告、报道和估算只作参考。
</footer></main></body></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description='离线整理已检索的海外营销案例')
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    path, dest = args.input.expanduser(), args.out.expanduser()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError('请提供不超过 1 MiB 的本地案例 JSON 文件。')
    if dest.exists() or dest.is_symlink() or '..' in dest.parts:
        raise ValueError('请指定新的输出目录，保留之前的案例。')
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_fields)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError('请检查输入 JSON 格式和 UTF-8 编码。') from exc
    result = analyze(data)
    document = page(result)
    campaign = json.dumps(result['campaign'], ensure_ascii=False, indent=2)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    (dest / '海外营销案例.html').write_text(document, encoding='utf-8')
    with (dest / '商品改进清单.csv').open('x',encoding='utf-8-sig',newline='') as handle:
        writer=csv.writer(handle)
        writer.writerow(['类型','讨论商品','买家反馈','改进建议','验证办法','发布日期','原文链接'])
        writer.writerows(result['feedback'])
    (dest / 'campaign.json').write_text(campaign + '\n', encoding='utf-8')
    return dict(ok=True, directory=str(dest.resolve()), method=result['campaign']['method'],
                feedback=len(result['feedback']), signals=len(result['campaign']['examples']), references=sum(bool(e['issue']) for e in result['rows']),
                excluded=sum(result['rejected'].values()))


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
