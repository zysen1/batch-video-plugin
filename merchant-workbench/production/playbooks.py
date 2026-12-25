"""Prepare an offline review of supplied posts. No search, fetching or ranking."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit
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
PLATFORMS = {'youtube': 'YouTube', 'youtubeshorts': 'YouTube', 'tiktok': 'TikTok',
             'instagram': 'Instagram', 'instagramreels': 'Instagram'}
# An unlabelled number could be a year, price, duration, impression estimate or
# follower total. Admit one counter as printed on the post, with its exact unit.
NUMBER = (r'(?:[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3}|[1-9][0-9]{0,11}|'
          r'[1-9][0-9]{0,2}(?:\.[0-9]{1,2})?\s*(?:[KMB]|万|萬|億|亿))')
UNIT = (r'(?:views?|plays?|likes?|comments?|shares?|Aufrufe|Kommentare|Gefällt mir|'
        r'次?观看|次?播放|次?浏览|播放量|观看次数|点赞数?|个?赞|条?评论|次?分享|'
        r'回視聴|視聴回数|回再生|いいね|コメント)')
COUNTER = re.compile(rf'(?:{NUMBER}\s*{UNIT}|{UNIT}[ :：]+{NUMBER}(?:\s*[次回])?)', re.I | re.ASCII)
CONTEXT = re.compile(r'\b(?:ads?|advertisement|sponsored|paid partnership|press release|news|'
                     r'forecast|predicted|estimated|Ad Library|Anzeige|Werbung|Nachrichten)\b|'
                     r'在投|广告|新闻|推算|估算|预计|新闻稿|ニュース|広告', re.I)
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
            re.search(r'[^\x20-\x7e‘’“”–—…£€]|[{}\\`@]', text)):
        raise ValueError(f'{field} 请用 1–{limit} 字符的单行英文，去掉网址、公式和特殊标记。')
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
    return None


def review(row, start, end):
    if not isinstance(row, dict):
        return None, '字段不完整'
    platform = PLATFORMS.get(line(row.get('platform'), 32).lower().replace(' ', ''))
    target = original(row.get('url'), platform)
    if not target:
        return None, '非支持平台的公开原帖链接'
    raw_date = line(row.get('date'), 10)
    try:
        published = date.fromisoformat(raw_date)
    except ValueError:
        return None, '日期无效'
    if published.isoformat() != raw_date or not start <= published <= end:
        return None, '不在时间范围内'
    title = line(row.get('title'), 240)
    if not title:
        return None, '字段不完整'
    reason = line(row.get('reason'), 450)
    metric = line(row.get('metric'), 160)
    method = line(row.get('method'), 12)
    issue = ''
    if CONTEXT.search(title + ' ' + reason):
        issue = '广告、报道或估算不能证明自然热度'
    elif not reason or method not in STYLES:
        issue = '缺少迁移理由或创意方法'
    elif not metric:
        issue = '缺少原帖公开计数'
    elif not COUNTER.fullmatch(metric):
        issue = '缺少可识别的单项观看或互动计数'
    example = dict(title=title, url=target[1], platform=platform, date=raw_date, metric=metric, reason=reason)
    return (platform, target[0]), dict(example=example, method=method, issue=issue)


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
    zone = ZONES[market]
    if today is None:
        try:
            today = datetime.now(ZoneInfo(zone)).date()
        except ZoneInfoNotFoundError:
            zone, today = 'UTC', datetime.now(timezone.utc).date()
    first = today - timedelta(days=days-1)
    seen, rejected = {}, Counter()
    for row in rows:
        key, entry = review(row, first, today)
        if not key:
            rejected[entry] += 1
        elif key in seen:
            rejected['重复原帖'] += 1
            old = seen[key]
            if any(old['example'][k] != entry['example'][k] for k in ('date', 'metric')):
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
    for key, default in defaults.items():
        value = data.get(key)
        campaign[key] = copy_line(default if value in ('', None) else value, key)
    campaign['examples'] = [e['example'] for e in signals[:8]]
    return dict(product=product, market=market, zone=zone, first=first, today=today, days=days,
                rows=entries, rejected=rejected, campaign=campaign)


def card(entry):
    item = {k: escape(v) for k, v in entry['example'].items()}
    detail = escape(entry['issue']) or '原帖计数'
    badge = 'pending' if entry['issue'] else 'signal'
    name = STYLES[entry['method']][0] if entry['method'] in STYLES else '方向待选'
    return f"""<article><small>{item['platform']} · {item['date']} · {name}</small>
<h3><a target="_blank" rel="noopener noreferrer" href="{item['url']}">{item['title']} ↗</a></h3>
<p class="{badge}">{detail}</p><b>{item['metric'] or '未提供可读计数'}</b>
<p>{item['reason'] or '待补充与商品的关联。'}</p></article>"""


CSS = """
:root{color-scheme:light dark;--bg:#f5f8f7;--paper:white;--ink:#142f2c;--soft:#526763;--edge:#dbe5e2;--accent:#087669;--amber:#92601c}
@media(prefers-color-scheme:dark){:root{--bg:#101c1a;--paper:#182825;--ink:#eef8f5;--soft:#aac4bd;--edge:#354b46;--accent:#78dfcf;--amber:#ffcc80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1040px;margin:auto;padding:32px clamp(16px,4vw,40px) 52px}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,4vw,38px);margin:5px 0}h2{font-size:20px;margin:26px 0 10px}
h3{font-size:17px;line-height:1.4;margin-top:6px}a{color:inherit;text-decoration-color:var(--accent);text-underline-offset:4px}
p,small,dt,footer{color:var(--soft)}p{margin-top:8px}small,dt,footer{font-size:13px}
strong,.signal{color:var(--accent)}.pending{color:var(--amber)}.signal,.pending{font-size:13px;font-weight:600;margin:14px 0 2px}
article,section{border-radius:12px;background:var(--paper);padding:20px;border:1px solid var(--edge)}
section{border-top:3px solid var(--accent);margin-top:20px}section h2{margin:0 0 6px}
.grid,dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(280px,100%),1fr));gap:12px}
dl{margin:18px 0 0;padding-top:14px;border-top:1px solid var(--edge)}dd{font-weight:600;margin:2px 0}
footer{margin-top:28px;border-top:1px solid var(--edge);padding-top:14px}
@media print{article,section{break-inside:avoid}a:after{display:block;content:attr(href);font-size:11px}}
"""


def page(result):
    campaign = result['campaign']
    product = escape(result['product'])
    method, direction, _, _ = STYLES[campaign['method']]
    grouped = [[e for e in result['rows'] if bool(e['issue']) == pending] for pending in (False, True)]
    groups = ''.join(f'<h2>{label} · {len(rows)}</h2><div class="grid">' +
                     ''.join(map(card, rows)) + '</div>'
                     for label, rows in zip(('原帖信号', '待验证的参考'), grouped) if rows)
    omitted = '，'.join(f'{reason} {n} 条' for reason, n in result['rejected'].items())
    imported = len(campaign['examples'])
    note = f'制作文件按输入顺序收录 {imported} 条信号。' if imported else '制作文件未附案例。'
    counts = f'有公开计数的原帖 {len(grouped[0])} 条，另有 {len(grouped[1])} 条待验证。'
    if not grouped[0]:
        counts = '没有符合条件的原帖计数。以下创意只供测试，尚无热度依据。'
    draft = ''.join(f'<div><dt>{label}</dt><dd>{escape(campaign[k])}</dd></div>'
                    for k, label in zip(LIMITS, ('前两秒', '结尾引导', '海报标题', '海报副标题')))
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>海外营销案例 · {product}</title>
<style>{CSS}</style></head><body><main>
<strong>跨境营销　/　{result['market']} · 近 {result['days']} 天</strong><h1>{product}</h1>
<small>{result['first']} 至 {result['today']} · {result['zone']}</small>
<p>{counts}</p>
<section><h2>本轮测试 · {method}</h2>{direction}
<p>先用自己的商品素材拍两版，只替换前两秒。在同一渠道与相同观察期内比较留存，再看商品页点击率。</p>
<dl>{draft}</dl></section>{groups}
<footer>本页离线整理输入资料，未联网核对原文。请打开来源复核日期、计数、相关性和授权。
不同平台、发布时间和指标不可直接比较，单项计数不能证明热门排名或成交效果。
{note}{('已排除' + omitted + '。') if omitted else ''}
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
    (dest / 'campaign.json').write_text(campaign + '\n', encoding='utf-8')
    return dict(ok=True, directory=str(dest.resolve()), method=result['campaign']['method'],
                signals=len(result['campaign']['examples']), references=sum(bool(e['issue']) for e in result['rows']),
                excluded=sum(result['rejected'].values()))


if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
