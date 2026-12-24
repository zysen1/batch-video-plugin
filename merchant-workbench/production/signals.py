"""Recent public editorial and search signals, for human review before posting.

Only fixed category queries and a country code leave this process. No product
URL, customer material, cookies or credentials are sent. Feed text is data.
"""
import datetime as dt
from email.utils import parsedate_to_datetime
from html import unescape
import json
import queue
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

UTC = dt.timezone.utc
WINDOW = dt.timedelta(hours=72)
LIMIT = 1_500_000
NOTICE = '仅为近 72 小时公开选题候选。已筛来源、标题和时间，未核验正文、热度及素材授权。请打开原文复核，不照搬报道中的品牌、价格或功效。'
ALIASES = {
    'USA':'US', '美国':'US', 'UNITED STATES':'US', 'UK':'GB', '英国':'GB',
    '加拿大':'CA', '澳大利亚':'AU', '澳洲':'AU', '德国':'DE', '法国':'FR',
    '西班牙':'ES', '日本':'JP', '新加坡':'SG', '意大利':'IT', '荷兰':'NL',
}
# Locale-specific searches use the country's Google News edition. Never fall
# back to a US feed if the requested market has no available edition.
LOCAL = {
    'DE':('de','Fleecejacke|Winterjacke|Lagenlook','Kopfhörer|Reisekopfhörer'),
    'FR':('fr','veste polaire|tenue hiver','casque audio|casque sans fil'),
    'ES':('es','forro polar|chaqueta de invierno','auriculares|cascos inalámbricos'),
    'JP':('ja','フリース|冬コーデ|重ね着','ヘッドホン|ヘッドフォン'),
    'IT':('it','giacca in pile|giacca invernale','cuffie audio|cuffie wireless'),
    'NL':('nl','fleecejack|winterjas','koptelefoon|hoofdtelefoon'),
}
QUERIES = {
    'garment': ('fleece jacket|winter layers|ski jacket|fleece jackets|layering',
                'winter layering|winter outfits|fleece jackets|winter style'),
    'headphones': ('over-ear headphones|noise-cancelling headphones|headphones',
                   'travel headphones|headphones for travel|headphones for|travel essentials'),
}
AVOID = re.compile(
    r'\b(?:kill(?:ed|s)?|dead|dies?|death|victim|tragedy|terror|shooting|war|crime|murder|'
    r'disaster|emergency|accident|fatal|warning|storm|outage|lawsuit|medical|cancer|surgery|'
    r'health|hearing loss|doctor|recall(?:ed|s)?|dangerous|injur\w*|unsafe|fire|arrest\w*|'
    r'leak(?:ed|s)?|logo|launch(?:es|ed)?|releases?|kids?|children|specifications?|'
    r'bone conduction|in.ear|boots?|sneakers?|cardigans?|couples?|aged|over 40|'
    r'blue jackets|yellow jackets|bad|worst|avoid|hate|not so much|failed|failures?|'
    r'cheapest|save|savings|buy now|selling|sale|deals?|discounts?|clearance|coupon|'
    r'prices?|all-time low|half.price|sponsored|press release)\b|[$€£¥]\s*\d|\d\s*%|'
    r'死亡|事故|危険|手術|災害|セール|リコール', re.I)
# Higher scores mean closer visual fit, not higher search traffic.
LAYER = re.compile(r'\b(?:winter (?:layers?|layering|outfits|looks)|cold.weather outfits?|'
                   r'lagenlook|tenue hiver|winterjacke|chaqueta de invierno|giacca invernale|winterjas)\b|冬コーデ|重ね着', re.I)
FLEECE = re.compile(r'\b(?:fleece (?:jackets?|pullovers?|vests?|layers?|sweaters?)|'
                    r'fleecejacke\w*|veste polaire|forro polar|giacca in pile|fleecejack\w*)\b|フリース', re.I)
OUTDOOR = re.compile(r'\b(?:ski|winter|hiking|outdoor|insulated|trail|mountain|snow) (?:shells?|jackets?|layers?|coats?)\b', re.I)
AUDIO = re.compile(r'\b(?:headphones?|kopfhörer\w*|casque (?:audio|sans fil)|auriculares|'
                   r'cascos inalámbricos|cuffie (?:audio|wireless)|koptelefoon|hoofdtelefoon)\b|ヘッド(?:ホン|フォン)', re.I)
TRIP = re.compile(r'\b(?:travell?\w*|flight\w*|airports?|airpl\w*|flying|commut\w*|trains?|carry.on|reise\w*|voyage|viaje)\b|旅行|通勤', re.I)
PACK = re.compile(r'\b(?:travel|airport|carry.on|flight) (?:essentials?|packing list|must.haves?)\b', re.I)


def _idea(category, title):
    if AVOID.search(title):
        return None
    if category == 'garment':
        if LAYER.search(title):
            score = 7 if re.search(r'winter layering|lagenlook|重ね着',title,re.I) else 5
            return score, 'WINTER LAYERS', '标题讨论冬季穿搭。以拉链、立领特写切换到整件旋转，展示叠穿时的轮廓。'
        if FLEECE.search(title):
            return 5, 'FLEECE TEXTURE', '标题直接提到摇粒绒。用织纹近景切到袖口、胸袋和整件造型。'
        if OUTDOOR.search(title):
            return 3, 'OUTDOOR LAYERS', '户外夹克是相邻话题。演示中层穿搭，避免暗示防水或滑雪防护性能。'
    elif category == 'headphones':
        if AUDIO.search(title):
            if TRIP.search(title):
                return 6, 'TRAVEL MODE', '标题同时提到出行和耳机。用登机牌式转场带出头梁、耳罩和完整轮廓。'
            if re.search(r'\b(?:music|listening|playlist|sound|studio|audio|listens?)\b',title,re.I):
                return 5, 'LISTEN CLOSER', '耳机与聆听场景相关。以节拍线条衔接耳罩细节和整体旋转，无需借用原曲。'
            return 3, 'OVER THE EAR', '标题涉及耳机。可展示头梁和耳罩结构，报道所述型号与性能不能直接套用。'
        if PACK.search(title):
            return 2, 'TRAVEL MODE', '标题讨论旅行必备品。把耳机放入随身清单场景，不暗示媒体推荐该产品。'
    return None


def _sources(category, market):
    lang, garments, phones = LOCAL.get(market, ('en', '', ''))
    queries = [garments if category == 'garment' else phones] if garments else QUERIES[category]
    for index, terms in enumerate(queries):
        q = '('+' OR '.join('"'+term+'"' for term in terms.split('|'))+') when:3d'
        args = dict(q=q,hl=f'en-{market}' if lang=='en' else lang,gl=market,ceid=f'{market}:{lang}')
        yield f'Google News {market} #{index+1}', 'https://news.google.com/rss/search?'+urlencode(args)
    yield 'Google Trends '+market, 'https://trends.google.com/trending/rss?geo='+market
    if market == 'US':
        yield ('GearJunkie','https://gearjunkie.com/feed') if category == 'garment' else ('SoundGuys','https://www.soundguys.com/feed/')
    elif market == 'GB' and category == 'garment':
        yield 'The Guardian', 'https://www.theguardian.com/fashion/rss'


class _Direct(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _read(url):
    req = Request(url, headers={'User-Agent':'Spotdesk/4.2 (RSS reader; local research)',
                                'Accept':'application/rss+xml, application/xml, text/xml'})
    with build_opener(_Direct).open(req, timeout=7) as reply:
        raw = reply.read(LIMIT+1)
    if len(raw) > LIMIT or re.search(rb'<!DOCTYPE|<!ENTITY|\x00',raw,re.I):
        raise ValueError('订阅内容超限或格式不受支持')
    return ET.fromstring(raw)


def _clean(text):
    text = re.sub(r'<[^>]*>', '', unescape(text or ''))
    return ' '.join(text.split())


def _valid_url(link):
    if len(link)>2048 or re.search(r'[\s\x00-\x1f\\]',link):
        return False
    try:
        url = urlsplit(link)
        return (url.scheme == 'https' and not url.username and not url.password
                and url.port in (443, None) and len(url.path)>1
                and bool(re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,24}',url.hostname or '')))
    except ValueError:
        return False


def _iso(t):
    return t.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00','Z')


def _candidates(root, provider, category, market, now):
    for item in root.findall('.//item')[:120]:
        try:
            date = parsedate_to_datetime(item.findtext('pubDate') or '')
            if not date.tzinfo or not now-WINDOW <= date <= now:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        title = _clean(item.findtext('title'))
        link = (item.findtext('link') or '').strip()
        if not (3 <= len(title) <= 220 and _valid_url(link)):
            continue
        source = provider
        if provider.startswith('Google News'):
            publisher = _clean(item.findtext('source'))
            if not publisher or len(publisher)>90:
                continue
            if title.endswith(' - '+publisher):
                title = title[:-len(publisher)-3].strip()
            source = publisher+' · Google News '+market
        elif provider.startswith('Google Trends'):
            # pubDate is the start time of this *search*, not the publication
            # time of an associated story. Link to the actual search instead.
            if urlsplit(link).hostname != 'trends.google.com':
                continue
            link = 'https://trends.google.com/trends/explore?'+urlencode(dict(geo=market,q=title,date='now 7-d'))
        match = _idea(category,title)
        if match:
            score, angle, reason = match
            if provider.startswith('Google Trends'):
                score += 1
            yield score, dict(title=title,url=link,date=_iso(date),source=source,angle=angle,
                              reason=reason,status='candidate')


def collect(category, market):
    """Return up to six distinct, time-bounded topic leads or an empty list."""
    now = dt.datetime.now(UTC)
    result = dict(items=[],errors=[],checkedAt=_iso(now),notice=NOTICE)
    country = str(market).strip().upper()
    country = ALIASES.get(country,country)
    if not isinstance(category,str) or category not in QUERIES or not re.fullmatch('[A-Z]{2}',country):
        result['errors'].append('该品类或市场暂未配置可用的选题来源。')
        return result
    work = dict(_sources(category,country))
    responses = queue.Queue()

    def query(name, url):
        try:
            doc = _read(url)
            if doc.tag != 'rss':
                raise ValueError('来源没有返回 RSS')
            responses.put((name,list(_candidates(doc,name,category,country,now)),None))
        except HTTPError as exc:
            responses.put((name,[],f'HTTP {exc.code}'))
        except (URLError,OSError,ET.ParseError,ValueError) as exc:
            responses.put((name,[],type(exc).__name__))

    # One deadline for all feeds, including DNS. A stalled resolver cannot
    # prevent the host program from exiting. Only static public URLs are read.
    deadline = time.monotonic()+13
    for name,url in work.items():
        threading.Thread(target=query,args=(name,url),daemon=True).start()
    leads = []
    while work:
        try:
            name, matches, error = responses.get(timeout=max(0,deadline-time.monotonic()))
        except queue.Empty:
            break
        work.pop(name)
        if error:
            result['errors'].append(name+' · '+error)
        leads.extend(matches)
    result['errors'].extend(name+' · 超时' for name in work)
    titles, urls, angles = set(), set(), {}
    for score, item in sorted(leads,key=lambda x:(x[0],x[1]['date'],x[1]['title']),reverse=True):
        key = re.sub(r'\W+', '', item['title'].casefold())
        angle = item['angle']
        if not key or key in titles or item['url'] in urls or angles.get(angle,0)>=2:
            continue
        titles.add(key)
        urls.add(item['url'])
        angles[angle] = angles.get(angle,0)+1
        result['items'].append(item)
        if len(result['items'])==6:
            break
    if not result['items']:
        result['notice'] = '本次没有可核验的近期相关选题，建议使用常规商品主题。'+NOTICE
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('category',choices=tuple(QUERIES))
    parser.add_argument('market',nargs='?',default='US')
    args = parser.parse_args()
    print(json.dumps(collect(args.category,args.market),ensure_ascii=False,indent=2))
