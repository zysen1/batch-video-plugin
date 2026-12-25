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
    'garment': ('street style|outfit ideas|everyday outfits|layering',
                'seasonal style|winter outfits|fleece jackets|summer outfits'),
    'headphones': ('over-ear headphones|noise-cancelling headphones|headphones',
                   'travel headphones|headphones for travel|headphones for|travel essentials'),
    'backpack': ('travel backpack|travel backpacks|commuter backpack|laptop backpack',
                 'backpack packing|packing tips|carry-on packing|one bag travel'),
    'other': (),
}
PACK_TERMS = {'DE':'Rucksack|Reiserucksack|Handgepäck', 'FR':'sac à dos|bagage cabine',
              'ES':'mochila|equipaje de mano','JP':'リュック|バックパック|機内持ち込み',
              'IT':'zaino|bagaglio a mano','NL':'rugzak|handbagage'}
# A product name is a local hint. Only these public nouns can enter an RSS query.
NOUNS = ('coffee maker','coffee grinder','travel mug','water bottle','tumbler',
         'running shoes','desk lamp','reading lamp','phone case','power bank',
         'portable charger','wireless charger','mechanical keyboard','wireless mouse',
         'carry-on luggage','travel organizer','lunch box','air fryer','yoga mat',
         'camping tent','camping lantern','tote bag','sling bag','crossbody bag',
         'cycling helmet','sunglasses','smartwatch','camera lens','tripod','earbuds',
         'fleece jacket','windbreaker','rain jacket','summer dress','linen shirt',
         'hoodie','sweater','laptop backpack','travel backpack','daypack',
         'dog travel','bike trailer','bicycle trailer','bike rack','bicycle rack',
         'pet carrier','pet stroller','stroller','baby carrier','high chair','diaper bag',
         'cat carrier','dog harness','dog leash',
         'pet feeder','dog bed','bird feeder','ski rack','roof box','car seat',
         'bike bag','bicycle bag','bike lights','cycling gloves','hiking boots',
         'camping chair','camping stove','sleeping bag','hiking poles','kayak',
         'espresso machine','blender','stand mixer','robot vacuum','projector',
         'action camera','digital camera','portable speaker','gaming headset',
         'electric kettle','milk frother','pour over coffee','air purifier','humidifier',
         'cordless vacuum','vacuum cleaner','monitor arm','electric toothbrush',
         'electric scooter','electric bike','bike helmet','bike lock','trail camera')

# These are fixed, market-specific search terms, never pieces of the merchant's
# title or a photo description. A more specific pet term wins over "stroller".
TOPIC_TERMS = {
    'stroller': {
        'en':'stroller|strollers|pushchair|pram|jogging stroller|travel stroller',
        'DE':'Kinderwagen|Reisebuggy|Sportkinderwagen',
        'JP':'ベビーカー|ベビーバギー',
    },
    'coffee grinder': {
        'en':'coffee grinder|coffee grinders|burr grinder|espresso grinder|coffee mill',
        'DE':'Kaffeemühle|Kaffeemühlen|Espressomühle',
        'JP':'コーヒーミル|コーヒーグラインダー',
    },
}
SYNONYMS = (
    ('pet stroller',r'\b(?:dog|cat|pet) (?:stroller|pram|pushchair)s?\b|ペットカート|宠物推车'),
    ('stroller',r'\b(?:pushchairs?|prams?|kinderwagen|reisebuggy|sportkinderwagen)\b|ベビーカー|ベビーバギー|婴儿车|婴儿推车'),
    ('coffee grinder',r'\b(?:burr grinder|espresso grinder|coffee mill)s?\b|\b(?:kaffee|espresso)mühle[n]?\b|コーヒー(?:ミル|グラインダー)|磨豆机'),
    ('electric bike',r'\be bikes?\b'),
    ('electric scooter',r'\be scooters?\b'),
)

PET_TRIP = ('dog travel|traveling with dogs|travelling with dogs|dog-friendly trips|'
            'traveling with pets|road trips with dogs|pet travel')
RIDE = 'bike travel|cycling trips|cycle touring|bike touring|biking trails|bikepacking'
OUTING = {
    'stroller': 'traveling with a baby|travelling with a baby|traveling with a toddler|baby travel gear|family travel tips',
    'coffee grinder': 'grinding coffee|grind size|coffee brewing|home espresso|brewing coffee',
    'dog travel': PET_TRIP, 'pet carrier': PET_TRIP, 'pet stroller': PET_TRIP,
    'cat carrier': 'traveling with cats|pet travel',
    **{n:RIDE for n in ('bike trailer','bike rack','bicycle trailer','bicycle rack',
                       'bike bag','bicycle bag','cycling helmet','cycling gloves')},
    **{n:'camping tips|winter camping|camping checklist' for n in
       ('camping tent','camping lantern','camping chair','camping stove','sleeping bag')},
}


def product_hint(product):
    """Resolve a generic noun locally even when the title is just a model code."""
    from collections import Counter
    name = product.get('name','')
    if product.get('category') != 'other':
        return _topic(name)
    labels = list(dict.fromkeys(' '.join(i['alt'][:350].casefold().split()) for i in product.get('images',[]) if
              isinstance(i,dict) and isinstance(i.get('alt'),str)))[:16]
    votes = Counter(_topic(x) for x in labels)
    votes.pop('',None)
    # Reject duplicate descriptions and ties between unrelated products.
    key = votes.most_common(2)
    clear = key and key[0][1]>=2 and (len(key)==1 or key[0][1]>key[1][1])
    term = _topic(name) or (key[0][0] if clear else '')
    if term in ('bike trailer','bicycle trailer','pet carrier','pet stroller') and sum(
            bool(re.search(r'\b(?:dog|puppy)s?\b',x,re.I)) for x in labels)>=2:
        return 'dog travel'
    return term


def _topic(keyword):
    if not isinstance(keyword,str):
        return ''
    words=' '.join(re.findall(r'[^\W\d_]+',keyword[:350].casefold()))
    for term, pattern in SYNONYMS:
        if re.search(pattern,words):
            return term
    return next((term for term in NOUNS if re.search(r'\b'+term.replace('-',' ')+r's?\b', words)), '')
AVOID = re.compile(
    r'\b(?:kill(?:ed|s)?|dead|dies?|death|victim|tragedy|terror|shooting|war|crime|murder|'
    r'disaster|emergency|accident|fatal|warning|storm|outage|lawsuit|medical|cancer|surgery|'
    r'health|hearing loss|doctor|recall(?:ed|s)?|dangerous|injur\w*|unsafe|fire|arrest\w*|'
    r'leak(?:ed|s)?|logo|launch(?:es|ed)?|releases?|kids?|children|specifications?|'
    r'bone conduction|in.ear|boots?|sneakers?|cardigans?|couples?|aged|over 40|'
    r'blue jackets|yellow jackets|bad|worst|avoid|hate|not so much|failed|failures?|'
    r'cheapest|save|savings|buy now|selling|sale|deals?|discounts?|clearance|coupon|'
    r'prices?|all-time low|half.price|sponsored|press release)\b|[$€£¥]\s*\d|\d\s*%|'
    r'死亡|事故|危険|手術|災害|セール|リコール|'
    r'\b(?:stolen|steal\w*|theft|robbery|crash\w*|hit by|struck|dragging|abandon\w*|'
    r'unattended|missing|suspicious|police|kidnapp\w*|hospital\w*|evacuat\w*)\b', re.I)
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
BACKPACK = re.compile(r'\b(?:backpacks?|daypacks?|rucksacks?|reiserucksack|sacs? à dos|mochilas?|zaino|rugzak)\b|リュック|バックパック', re.I)
PACKING = re.compile(r'\b(?:packing (?:tips|list|hacks?|light)|pack light|one.bag travel|carry.on packing|handgepäck|bagage cabine|equipaje de mano|bagaglio a mano|handbagage)\b|機内持ち込み',re.I)
STYLE = re.compile(r'\b(?:street style|outfit ideas|everyday outfits?|summer outfits?)\b',re.I)
STROLLER_USE = re.compile(r'\b(?:review\w*|choos\w*|picking|guide|compact|fold\w*|storage|'
                          r'carry.on|lightweight|travel\w*|airport\w*|luggage|hiking|walking|'
                          r'jogging|running|everyday|vacation\w*|on the go|tips|gear|essentials?|'
                          r'test\w*|kauf\w*|reise\w*|urlaub\w*|handgepäck|leicht\w*)\b|'
                          r'旅行|手荷物|選び方|収納|折りたたみ|軽量|比較|お出かけ',re.I)


def _idea(category, title, topic='', market=''):
    # In a German title, “die” before a capitalised noun is an article.
    screened = re.sub(r'\b[Dd]ie (?=[A-ZÄÖÜ])','',title) if market=='DE' else title
    if AVOID.search(screened) or re.search(r'\b(?:Unfall|Rückruf|Notfall|verletzt|getötet|starb|Todesfall)\b',title,re.I):
        return None
    if topic in TOPIC_TERMS and category=='other':
        if topic=='stroller' and re.search(r'\b(?:cat|pet|dog|doll|rule|restriction|regulation|ban)s?\b|ペット|犬用|人形',title,re.I):
            return None
        terms = TOPIC_TERMS[topic]
        # A direct match is stronger than an adjacent lifestyle story.
        direct = any(re.search(r'\b'+re.escape(t)+r's?\b',title,re.I)
                     for t in terms['en'].split('|'))
        if market in terms:
            direct |= any(t.casefold() in title.casefold() for t in terms[market].split('|'))
        adjacent = any(re.search(r'\b'+re.escape(t)+r'\b',title,re.I)
                       for t in OUTING[topic].split('|'))
        if not direct and not adjacent:
            return None
        if topic=='stroller':
            # Avoid recurring newspaper column titles, sports props and crime
            # stories that mention a stroller without a relevant product use.
            if not adjacent and not STROLLER_USE.search(title):
                return None
            if TRIP.search(title) or re.search(r'\bluggage\b|手荷物',title,re.I):
                return (9 if direct else 4,'PACK FOR A TRIP',
                        '从接驳与行李收纳切入，有实拍证据时展示推车折叠前后。不承诺航司适配、承重或使用安全。')
            return (8 if direct else 4,'OUT FOR A WALK',
                    '以带娃出行的准备工作为切口，展示实拍中的推行或收纳细节。不推断适龄、安全性或航司登机规则。')
        return (8 if direct else 4,'MORNING BREW',
                '用早晨冲咖啡的操作顺序组织镜头，实拍展示器具细节，不借报道承诺研磨精度或风味。')
    if category == 'backpack':
        if BACKPACK.search(title):
            if re.search(r'commut\w+|laptop|office|work bag|everyday',title,re.I):
                return 8,'OFFICE RUN','标题与通勤包有关。用上班随身物品提问，展示已拍到的收纳细节，不推测电脑适配尺寸。'
            if TRIP.search(title) or PACKING.search(title):
                return 7,'PACK FOR A TRIP','从出行清单切入，先给背包全貌再看实际细节。不暗示符合特定航司尺寸限制。'
            return 5,'WHAT TO PACK?','以随身物品清单开场，用实拍图呈现包型和能核实的结构。'
        if PACKING.search(title):
            return 3,'PACKING LIST','标题涉及行李整理，提问观众最先收哪件物品。不引用媒体推荐或具体容量。'
    elif topic in OUTING and any(re.search(r'\b'+term.replace('-',r'[- ]')+r'\b',title,re.I)
                                 for term in OUTING[topic].split('|')):
        if 'pet travel' in OUTING[topic]:
            return 5,'TRAVEL TOGETHER','从带宠物出行切入，先看实拍使用场景，再看出行装备。不要推断承重、适用体型或交通规则。'
        return 4,'WEEKEND TRIP','从周末出行切入，用实拍展示出行装备的细节，避免把报道中的体验当成产品实测。'
    elif topic and re.search(r'\b'+topic.replace('-',r'.')+r's?\b',title,re.I):
        return 8,'IN THE DETAILS','标题与商品类别相符。使用有图为证的细节，不把报道中别款商品的卖点套用到本款。'
    elif category == 'garment':
        if STYLE.search(title):
            return 6,'HOW TO STYLE IT','从搭配选择切入，优先展示真人穿搭或商品全貌。'
        if LAYER.search(title):
            score = 7 if re.search(r'winter layering|lagenlook|重ね着',title,re.I) else 5
            return score, 'WINTER LAYERS', '标题讨论冬季穿搭。展示实际搭配或商品轮廓，避免猜测保温性能。'
        if FLEECE.search(title):
            return 5, 'LAYERING IDEAS', '标题提到抓绒穿搭。只有资料确认材质后再描述面料。'
        if OUTDOOR.search(title):
            return 3, 'OUTDOOR LAYERS', '户外夹克是相邻话题。演示中层穿搭，避免暗示防水或滑雪防护性能。'
    elif category == 'headphones':
        if AUDIO.search(title):
            if TRIP.search(title):
                return 6, 'TRAVEL MODE', '标题同时提到出行和耳机。用登机牌式转场带出头梁、耳罩和完整轮廓。'
            if re.search(r'\b(?:music|listening|playlist|sound|studio|audio|listens?)\b',title,re.I):
                return 5, 'LISTEN CLOSER', '耳机与聆听场景相关。以节拍线条衔接耳罩细节和整体旋转，无需借用原曲。'
            return 3, 'NOW LISTENING', '标题涉及耳机。展示外观，报道所述型号与性能不能直接套用。'
        if PACK.search(title):
            return 2, 'TRAVEL MODE', '标题讨论旅行必备品。把耳机放入随身清单场景，不暗示媒体推荐该产品。'
    return None


def _sources(category, market, topic=''):
    lang, garments, phones = LOCAL.get(market, ('en', '', ''))
    local={'garment':garments,'headphones':phones,'backpack':PACK_TERMS.get(market)}.get(category)
    queries = [local] if local else list(QUERIES[category])
    if topic and not local:
        terms=TOPIC_TERMS.get(topic,{})
        queries.insert(0,terms.get(market,terms.get('en',topic)))
        if topic in OUTING and category=='other' and lang=='en':
            queries.append(OUTING[topic])
    for index, terms in enumerate(queries):
        q = '('+' OR '.join('"'+term+'"' for term in terms.split('|'))+') when:3d'
        args = dict(q=q,hl=f'en-{market}' if lang=='en' else lang,gl=market,ceid=f'{market}:{lang}')
        yield f'Google News {market} #{index+1}', 'https://news.google.com/rss/search?'+urlencode(args)
    yield 'Google Trends '+market, 'https://trends.google.com/trending/rss?geo='+market
    if market == 'US' and category != 'other':
        yield ('SoundGuys','https://www.soundguys.com/feed/') if category=='headphones' else ('GearJunkie','https://gearjunkie.com/feed')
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


def _candidates(root, provider, category, market, now, topic=''):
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
        match = _idea(category,title,topic,market)
        if match:
            score, angle, reason = match
            if provider.startswith('Google Trends'):
                score += 1
            yield score, dict(title=title,url=link,date=_iso(date),source=source,angle=angle,
                              reason=reason,status='candidate')


def collect(category, market, keyword=''):
    """Return up to six distinct, time-bounded topic leads or an empty list."""
    now = dt.datetime.now(UTC)
    result = dict(items=[],errors=[],checkedAt=_iso(now),notice=NOTICE)
    country = str(market).strip().upper()
    country = ALIASES.get(country,country)
    if not isinstance(category,str) or category not in QUERIES or not re.fullmatch('[A-Z]{2}',country):
        result['errors'].append('该品类或市场暂未配置可用的选题来源。')
        return result
    topic = _topic(keyword)
    if category=='other' and not topic:
        result['notice']='未识别到可安全检索的具体品类，未发送商品信息。'
        return result
    work = dict(_sources(category,country,topic))
    result.update(topic=topic,feedsChecked=len(work),feedsRead=0)
    responses = queue.Queue()

    def query(name, url):
        try:
            doc = _read(url)
            if doc.tag != 'rss':
                raise ValueError('来源没有返回 RSS')
            responses.put((name,list(_candidates(doc,name,category,country,now,topic)),None))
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
        else:
            result['feedsRead']+=1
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
    if not result['feedsRead']:
        result['notice'] = '本次选题来源均未返回可读内容，暂用常规商品主题，请稍后联网重试。'
    elif not result['items']:
        result['notice'] = '本次没有可核验的近期相关选题，建议使用常规商品主题。'+NOTICE
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('category',choices=tuple(QUERIES))
    parser.add_argument('market',nargs='?',default='US')
    parser.add_argument('--keyword',default='')
    args = parser.parse_args()
    print(json.dumps(collect(args.category,args.market,args.keyword),ensure_ascii=False,indent=2))
