#!/usr/bin/env python3
"""Read public, explicitly linked B2B contacts. Prepare offline drafts only."""
import argparse
import csv
import datetime as dt
import html
import http.client
import json
import re
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

if __package__:
    from . import catalog
else:
    import catalog

AGENT = 'MerchantContacts'
MAX_SITES, MAX_PAGES, MAX_REQUESTS, WORKERS = 50, 3, 8, 4
SITE_TIMEOUT, REQUEST_TIMEOUT, INTERVAL = 30, 7, 0.6
MAX_INPUT = 256 * 1024
STATUS = {'email': '公开商务邮箱', 'form': '仅联系表单', 'none': '未找到', 'restricted': '访问受限或拒绝联系',
          'unavailable': '暂无法读取'}
# Only exact functional mailbox names. A person's name, country-specific suffix
# or catch-all mailbox cannot be inferred from a contact's job title.
ROLES = [
    ('采购', 'procurement purchasing purchase sourcing buyers buying vendor vendors supplier suppliers einkauf beschaffung shiire'),
    ('批发', 'wholesale wholesalers b2b trade distribution distributors distributor haendler vertriebspartner grosshandel oroshi'),
    ('合作', 'partners partner partnership partnerships business businessdevelopment business.development '
           'bizdev businessdev cooperation kooperation kooperationen partnermanagement teikei'),
    ('销售', 'sales sales.team export exports international.sales vertrieb verkauf eigyo eigyou'),
]
ROLE = {name: i for i, (_, names) in enumerate(ROLES) for name in names.split()}
MAIL = re.compile(r"(?<![a-z0-9.!#$%&'*+/=?^_{}|~-])([a-z][a-z0-9._-]{0,63})@"
                  r'([a-z0-9.-]{1,245}\.[a-z]{2,63})(?![a-z0-9_-]|\.[a-z0-9])', re.I | re.ASCII)
CONSUMER = {'gmail.com', 'googlemail.com', 'yahoo.com', 'outlook.com', 'hotmail.com', 'icloud.com',
            'mail.com', 'proton.me', 'protonmail.com', 'qq.com', '163.com', '126.com', 'gmx.de', 'web.de'}
# This deliberately narrow list is for matching addresses printed on the page.
# It never adds an origin to the HTTP allowlist or tries arbitrary parent domains.
STORE_PREFIXES = {'store','shop','wholesale','b2b','sales'}
BUSINESS_SUFFIXES = {'com','net','org','biz','de','co.uk','org.uk','co.jp','or.jp'}
SHARED = {'myshopify.com','shopify.com','bigcartel.com','shoplineapp.com','mybigcommerce.com',
          'squarespace.com','wordpress.com','blogspot.com','amazonaws.com','wixsite.com','weebly.com',
          'cloudfront.net','godaddysites.com','squareup.com','ecwid.com','jimdo.com','appspot.com',
          'google.com','tumblr.com','strikingly.com','etsy.com','amazon.com','ebay.com','gumroad.com',
          'herokuapp.com','azurewebsites.net','blogspot.de','duckdns.org','firebaseapp.com',
          'uk.com','eu.com','de.com','us.com','jp.net','uk.net','us.org','com.de'}
UNSAFE = re.compile(r'(?:^|[/;?&])(?:log[-_]?in|log[-_]?out|sign[-_]?in|sign[-_]?up|register|'
                    r'password|auth|dashboard|account|orders?|cart|unsubscribe|subscribe|submit|'
                    r'delete|send|tracking|payment|wp-admin|api|oauth|checkout)(?=[/?=.;&#_-]|$)', re.I)
SKIP = re.compile(r'career|jobs|privacy|support|returns?|service[-_ ]?center|faq|apply[-_ ]?now|'
                  r'newsletter|subscribe|presse|bewerbung|採用|求人|返品|售后|招聘|隐私|'
                  r'\b(?:shipping|deliveries|delivery|tax(?:es)?|warrant(?:y|ies)|polic(?:y|ies)|'
                  r'refunds?|terms|disclaimers?|legal|locator|clearance|versand|garantie)\b|'
                  r'contact\s+lens|配送|送料|保証|保修|运费', re.I)
TARGETS = [
    re.compile(r'\b(?:procurement|purchasing|suppliers?|vendors?|sourcing|wholesale|einkauf|grosshandel|'
               r'großhandel)\b|仕入|卸売|采购|批发', re.I),
    re.compile(r'\b(?:partner(?:ship)?s?|b2b|(?:trade|sales)\s+(?:contact|[ei]nquir(?:y|ies))|'
               r'kooperation(?:en)?)\b|取引|法人|商务|合作', re.I),
    re.compile(r'\b(?:contact(?:us|s)?|[ei]nquir(?:y|ies)|get in touch|kontakt(?:ieren)?)\b|'
               r'お問い?合わせ|お問合せ|联系我们', re.I),
    re.compile(r'\b(?:sales|dealers?|export|distribution|distributors?|vertrieb|impressum)\b|営業|经销', re.I),
]
REFUSAL = re.compile(r'\b(?:no (?:sales |commercial |marketing )?(?:solicitation|solicitations|pitches)|'
                     r'(?:do not|don.t) (?:send (?:us )?unsolicited|contact us (?:for|with) (?:sales|marketing))|'
                     r'we do not accept unsolicited|keine (?:werbung|werbemails|werbe-e-mails))\b|'
                     r'営業(?:目的|メール|でのお問い合わせ).{0,24}(?:お断り|禁止|ご遠慮)|谢绝推销|拒绝营销', re.I)
WALL = re.compile(r'captcha challenge|access denied|checking your browser|verify (?:that )?you are human|'
                  r'(?:sign|log) in to (?:view|access|continue)|请先登录|登录后查看|アクセスが拒否', re.I)


class Restricted(ValueError):
    """A refusal or access boundary. Never try another route through it."""


def field(obj, key, size, required=False):
    value = obj.get(key, '')
    if (not isinstance(value, str) or len(value) > size
            or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]', value)):
        raise ValueError(f'请核对 {key} 字段，长度上限为 {size} 个字符。')
    value = ' '.join(value.split())
    if required and not value:
        raise ValueError(f'请填写 {key}。')
    return value


def website(url, hosts=None):
    p = catalog.check_url(url, hosts)
    path = unquote(p.path)
    if (p.hostname.removeprefix('www.') in CONSUMER or UNSAFE.search(path + '?' + unquote(p.query))
            or re.search(r'(?:^|/)\.{1,2}(?:/|$)|%(?:2f|2e|5c)', path, re.I)
            or catalog.NOT_IMAGE.search(path) or catalog.DIRECT_IMAGE.search(path)):
        raise ValueError('请提供公开的企业官网。')
    return urlunsplit(('https', p.hostname, p.path or '/', p.query, ''))


def normalize(payload):
    if not isinstance(payload, dict):
        raise ValueError('输入必须是商品和公司列表组成的 JSON 对象。')
    spec = {k: field(payload, k, n, required) for k, n, required in (
        ('product', 180, True), ('url', 2048, False), ('pitch', 750, True), ('brand', 140, False),
        ('market', 2, True), ('audience', 180, True))}
    if spec['url']:
        catalog.check_url(spec['url'])
    if spec['market'] not in ('US', 'GB', 'DE', 'JP'):
        raise ValueError('market 请选择 US、GB、DE 或 JP。')
    companies = payload.get('companies')
    if not isinstance(companies, list) or not 1 <= len(companies) <= MAX_SITES:
        raise ValueError(f'每批请提供 1 至 {MAX_SITES} 家目标公司。')
    unique = {}
    for i, obj in enumerate(companies, 1):
        if not isinstance(obj, dict):
            raise ValueError(f'第 {i} 家公司格式错误。')
        company = {k: field(obj, k, n, needed) for k, n, needed in (
            ('name', 160, True), ('url', 2048, True), ('reason', 420, False), ('opening', 420, False))}
        try:
            company['url'] = website(company['url'])
        except ValueError:
            raise ValueError(f'第 {i} 家公司的网址须为公开 HTTPS 官网，请去除登录信息和片段。') from None
        host = urlsplit(company['url']).hostname.removeprefix('www.')
        unique.setdefault(host, company)
    return spec, list(unique.values()), len(companies)


def request(url, robots, deadline):
    """One anonymous, bounded GET. Redirect decisions belong to Site."""
    p = catalog.check_url(url)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_default_certs()
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError()
    conn = catalog.PublicConnection(p.hostname, timeout=min(REQUEST_TIMEOUT, remaining), context=tls)
    try:
        path = quote(p.path or '/', safe="/!$&'()*+,;=:@-._~%")
        query = quote(p.query, safe="/?:@!$&'()*+,;=-._~%")
        conn.request('GET', urlunsplit(('', '', path, query, '')), headers={
            'User-Agent': AGENT + '/1.0', 'Accept-Encoding': 'identity', 'Connection': 'close',
            'Accept': 'text/plain' if robots else 'text/html, application/xhtml+xml'})
        with conn.getresponse() as res:
            if res.status != 200:
                return res.status, res.getheader('Location') or ''
            mime = res.headers.get_content_type()
            if robots and mime != 'text/plain':
                raise Restricted('站点抓取规则格式无法确认。')
            if not robots and mime not in ('text/html', 'application/xhtml+xml'):
                raise ValueError('非网页资源。')
            data = catalog.read_limited(res, 512*1024 if robots else 2*catalog.MIB, deadline)
            charset = (res.headers.get_content_charset() or '').lower()
            if robots or charset not in ('shift_jis', 'iso-8859-1', 'windows-1252', 'gb18030'):
                charset = 'utf-8-sig'
            return 200, data.decode(charset, 'strict' if robots else 'replace')
    finally:
        conn.close()


def policy(text):
    """Parse group-specific Allow/Disallow, crawl delay and request rate."""
    groups, agents, rules, delay = [], [], [], 0
    for line in text.splitlines():
        k, _, value = line.split('#', 1)[0].partition(':')
        k, value = k.strip().lower(), value.strip()
        if k == 'user-agent' and value:
            if rules or delay:
                groups.append((agents, rules, delay))
                agents, rules, delay = [], [], 0
            agents.append(value.lower().split('/',1)[0])
        elif agents and k in ('disallow', 'allow'):
            rules.append((k == 'allow', unquote(value)))
        elif agents and k == 'crawl-delay' and re.fullmatch(r'\d{1,10}(?:\.\d+)?', value):
            delay = max(delay, float(value))
        elif agents and k == 'request-rate' and re.fullmatch(r'[1-9]\d{0,8}/\d{1,9}', value):
            count, per = map(int, value.split('/'))
            delay = max(delay, per/count)
    groups.append((agents, rules, delay))
    if re.search(r'<(?:html|!doctype|body)\b', text, re.I) or (text.strip() and not any(g[0] for g in groups)
            and any(line.split('#')[0].strip() and not line.lower().startswith('sitemap:') for line in text.splitlines())):
        raise Restricted('站点抓取规则无法确认。')
    selected = [g for g in groups if AGENT.lower() in g[0]]
    if not selected:
        selected = [g for g in groups if '*' in g[0]]
    return [rule for g in selected for rule in g[1] if rule[1]], max([INTERVAL]+[g[2] for g in selected])


def rule_matches(path, pattern):
    # Literal segments plus robots wildcards, without running site-provided regular expressions.
    anchored = pattern.endswith('$')
    parts = pattern.removesuffix('$').split('*')
    if len(parts) == 1:
        return path == parts[0] if anchored else path.startswith(parts[0])
    if not path.startswith(parts[0]):
        return False
    pos = len(parts[0])
    for part in parts[1:-1]:
        if part:
            start = path.find(part, pos)
            if start < 0:
                return False
            pos = start + len(part)
    return path[pos:].endswith(parts[-1]) if anchored else parts[-1] in path[pos:]


class Site:
    def __init__(self, url):
        base = urlsplit(url).hostname.removeprefix('www.')
        self.hosts = {base, 'www.'+base}
        self.policies = {}
        self.deadline = time.monotonic()+SITE_TIMEOUT
        self.requests = 0
        self.last = 0
        self.delay = INTERVAL

    def get(self, url, robots=False):
        if self.requests >= MAX_REQUESTS:
            raise TimeoutError()
        due = self.last + self.delay
        if max(time.monotonic(), due) >= self.deadline:
            raise TimeoutError()
        if due > time.monotonic():
            time.sleep(max(0, due-time.monotonic()))
        self.requests += 1
        self.last = time.monotonic()
        status, value = request(url, robots, self.deadline)
        if status in (401, 403, 407, 429, 451):
            raise Restricted(f'网站拒绝或限制访问（HTTP {status}）。')
        if status in (301, 302, 303, 307, 308):
            try:
                if not value:
                    raise ValueError()
                value = website(urljoin(url, value), self.hosts)
                if robots and urlsplit(value).path != '/robots.txt':
                    raise ValueError()
            except ValueError:
                raise Restricted('网站跳转超出了公开官网范围。') from None
        return status, value

    def check(self, url):
        p = urlsplit(url)
        if p.hostname not in self.policies:
            robot_url = 'https://' + p.hostname + '/robots.txt'
            for _ in range(3):
                code, value = self.get(robot_url, True)
                if code in (404, 410):
                    rules, delay = [], INTERVAL
                elif code == 200:
                    rules, delay = policy(value)
                elif code in (301, 302, 303, 307, 308):
                    robot_url = value
                    continue
                else:
                    raise Restricted('暂时无法确认站点抓取规则。')
                self.policies[p.hostname] = rules
                self.delay = max(self.delay, delay)
                break
            else:
                raise Restricted('站点抓取规则多次跳转。')
        path = unquote(p.path + ('?' + p.query if p.query else ''))
        allowed = max(((len(rule), allow) for allow, rule in self.policies[p.hostname]
                       if rule_matches(path, rule)), default=(0, True))[1]
        if not allowed:
            raise Restricted('站点抓取规则不允许读取此页。')

    def read(self, url):
        for _ in range(3):
            self.check(url)
            code, value = self.get(url)
            if code == 200:
                return url, value
            if code not in (301, 302, 303, 307, 308):
                raise ValueError('无法读取公开网页。')
            url = value
        raise Restricted('官网多次跳转，已停止。')


def priority(value):
    value = re.sub(r'[-_\s]+',' ',value)
    if not SKIP.search(value):
        return next((i for i, target in enumerate(TARGETS) if target.search(value)), None)


def mailbox_hosts(url, hosts):
    allowed = set(hosts)
    host = urlsplit(url).hostname.removeprefix('www.')
    prefix, _, parent = host.partition('.')
    name, _, suffix = parent.partition('.')
    if (prefix in STORE_PREFIXES and name and suffix in BUSINESS_SUFFIXES
            and parent not in CONSUMER and parent not in SHARED):
        allowed.add(parent)
    return allowed


class ContactPage(HTMLParser):
    """Parse displayed text, explicit mailto: links and contact forms, without running scripts."""
    VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
    HIDDEN = set('head script style template noscript svg iframe object code pre'.split())
    BLOCKS = set('address article aside br div footer h1 h2 h3 h4 header hr li main nav p section table td tr'.split())

    def __init__(self):
        super().__init__()
        self.stack, self.words, self.links, self.mailto, self.forms = [], [], [], [], []
        self.link = self.form = None
        self.login = False

    def handle_starttag(self, tag, attrs):
        a = {k:v or '' for k,v in attrs}
        invisible = ((self.stack and self.stack[-1][1]) or tag in self.HIDDEN or 'hidden' in a
                     or a.get('aria-hidden','').lower()=='true'
                     or re.search(r'(?:^|\s)(?:hidden|d-none|sr-only|visually-hidden)(?:$|\s)', a.get('class',''), re.I)
                     or re.search(r'display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:[; ]|$)',
                                  a.get('style',''), re.I))
        if len(self.stack)>200:
            raise ValueError('页面结构过深。')
        if tag not in self.VOID:
            self.stack.append((tag, bool(invisible)))
        if invisible:
            return
        if tag in self.BLOCKS:
            self.words.append(' ')
        if tag == 'a' and a.get('href') and len(self.links)<600:
            href = a['href'].strip()
            if href.lower().startswith('mailto:'):
                address = unquote(href[7:].split('?',1)[0])
                if MAIL.fullmatch(address):
                    self.mailto.append(address)
            else:
                self.link = [href, a.get('aria-label','')[:200]]
                self.links.append(self.link)
        if tag == 'form':
            self.form = {'label': ' '.join(a.get(x,'') for x in ('id','class','name','aria-label','action'))[:500],
                         'email':False,'message':False,'password':False}
            self.forms.append(self.form)
        if tag in ('textarea','input'):
            kind = a.get('type','').lower()
            if kind == 'password':
                self.login = True
            if self.form and kind not in ('hidden','submit','button') and 'disabled' not in a:
                self.form['email'] |= kind=='email' or 'email' in a.get('name','').lower()
                self.form['message'] |= tag=='textarea' or a.get('name','').lower() in ('message','inquiry')
                self.form['password'] |= kind=='password'

    def handle_endtag(self, tag):
        if tag in self.BLOCKS and self.stack and not self.stack[-1][1]:
            self.words.append(' ')
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                del self.stack[i:]
                break
        if tag == 'a':
            self.link = None
        elif tag == 'form':
            self.form = None

    def handle_data(self, data):
        if self.stack and self.stack[-1][1]:
            return
        self.words.append(data)
        if self.link and len(self.link[1])<200:
            self.link[1] += ' ' + data[:200]

    def extract(self, url, hosts):
        # An inline tag inside a personal address must not turn its suffix into a role address.
        text = ' '.join(''.join(self.words).split())
        if REFUSAL.search(text):
            raise Restricted('网站明确拒绝推销，请勿联系。')
        if WALL.search(text) or self.login:
            raise Restricted('页面要求验证身份或登录。')
        addresses = {}
        email_hosts = mailbox_hosts(url, hosts)
        for source in [*self.mailto, text]:
            for match in MAIL.finditer(source):
                role, host = match[1].lower(), match[2].lower()
                if role in ROLE and host in email_hosts:
                    addresses[role+'@'+host] = ROLE[role]
        form = any(f['email'] and f['message'] and not f['password'] and not SKIP.search(f['label'])
                   and (priority(f['label']) is not None or priority(url) is not None
                        or re.search(r'contact us|お問い合わせ|kontakt|联系我们',text,re.I))
                   for f in self.forms)
        candidates = {}
        for href,label in self.links:
            if not href or href.startswith(('#','?')):
                continue
            try:
                target = website(urljoin(url,href.split('#',1)[0]), hosts)
            except ValueError:
                continue
            p = urlsplit(target)
            if p.query or target==url:
                continue
            rank = priority(unquote(p.path)+' '+label)
            if rank is not None:
                candidates[target] = min(rank,candidates.get(target,99))
        return addresses, form, candidates


def scan(company):
    origin = company['url']
    site = Site(origin)
    pending = {origin:-1}
    seen, pages, addresses, forms = set(), [], {}, []
    status, note = 'none', '官网已查，未找到明确的同域商务邮箱或联系表单。'
    for _ in range(MAX_PAGES):
        if not pending:
            break
        target = min(pending, key=pending.get)
        del pending[target]
        seen.add(target)
        try:
            url, data = site.read(target)
            seen.add(url)
            pending.pop(url,None)
            parser = ContactPage()
            parser.feed(data)
            parser.close()
            emails, form, links = parser.extract(url,site.hosts)
            pages.append(url)
            for address, rank in emails.items():
                addresses.setdefault(address, {'email':address,'role':ROLES[rank][0], 'source':url})
            if form:
                forms.append(url)
            for link, rank in links.items():
                if link not in seen:
                    pending[link] = min(rank,pending.get(link,99))
            if emails and min(emails.values())<=1:
                break
        except Restricted as exc:
            status, note = 'restricted', str(exc)
            # Never retain outreach contacts for a site that refused solicitation or access.
            addresses.clear()
            forms.clear()
            break
        except (OSError, http.client.HTTPException, ValueError, AssertionError):
            status, note = 'unavailable', '无法完整读取官网，请稍后人工核对。'
            break
    contacts = sorted(addresses.values(), key=lambda r: ROLE[r['email'].split('@')[0]])
    if contacts:
        status, note = 'email', '官网公开的职能邮箱，尚未验证收件能力。'
    elif forms:
        status, note = 'form', '仅发现联系表单，使用前请核对受理范围。'
    return dict(**company,status=status,label=STATUS[status],note=note,pages=pages,
                emails=contacts,forms=forms,email=contacts[0]['email'] if contacts else '')


def draft(spec, row):
    if row['status']=='restricted':
        return {'subject':'','body':''}
    name, product, brand, market = row['name'], spec['product'], spec['brand'], spec['market']
    # Only merchant-supplied, verified text can enter a draft. The crawled page is never a prompt.
    item = f'{brand} {product}' if brand and not product.lower().startswith(brand.lower()) else product
    start = row['opening']
    role = row.get('emails', [{}])[0]['role'] if row.get('emails') else ''
    # A routing question is preferable to claiming an unverified buyer relationship.
    route = role in ('销售','合作')
    if market == 'JP':
        subject = f'{name}様向けの製品のご紹介｜{item}'
        lines = [f'{name} ご担当者様', start or f'貴社でのお取り扱いをご検討いただきたく、{item}をご紹介いたします。',
                 (f'{item}のご紹介です。' if start else '') + spec['pitch'], spec['url'],
                 '仕入れのご担当部署にお取り次ぎいただけますでしょうか。' if route else
                 'ご関心がございましたら、製品の詳細をお送りしてもよろしいでしょうか。',
                 '今後のご案内が不要な場合は、その旨をご返信ください。以後のご連絡を控えます。',
                 brand or '［会社名・担当者名］']
    elif market == 'DE':
        subject = f'{item} für das Sortiment von {name}'
        lines = [f'Guten Tag an das Team von {name},', start or 'ich möchte Ihnen ein Produkt für Ihr Sortiment vorstellen.',
                 f'{item} – {spec["pitch"]}', spec['url'],
                 'Könnten Sie meine Anfrage an den Einkauf weiterleiten?' if route else
                 'Darf ich Ihnen bei Interesse die Produktdetails zusenden?',
                 'Falls Sie keine weiteren Nachrichten wünschen, genügt eine kurze Antwort.',
                 'Freundliche Grüße\n'+(brand or '[Name und Unternehmen]')]
    else:
        subject = f'Could {item} fit the range at {name}?'
        question = {'销售':'Could you point me to the team that reviews new products?',
                    '合作':'Would your partnerships team be open to a brief product overview?',
                    '采购':'Would a one-page specification sheet help your team assess the fit?',
                    '批发':'Would your wholesale team like a short product overview?'}.get(
                        role, 'Would it help if I sent a short product overview for your buying team?')
        lines = [f'Hello {name} team,', start or f'I’m writing to ask whether {item} might fit your '
                 + ('range.' if market=='GB' else 'assortment.'),
                 (f'{item} — ' if start else '')+spec['pitch'], spec['url'],
                 question,
                 'If you prefer no further emails, just reply and I won’t follow up.',
                 'Best regards,\n'+(brand or '[Your name and company]')]
    return {'subject':subject, 'body':'\n\n'.join(line for line in lines if line)}


def csv_value(value):
    value = str(value)
    # A CSV can be opened directly in a spreadsheet.
    return ("'" if value.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠')) else '')+value


def md(value):
    return re.sub(r'([\\\x60*_\[\]#|!])', r'\\\1', html.escape(value, quote=False))


def write_text(report, dest):
    notes = ['# '+md(report['product'])+' · 开发信草稿',
             '仅供内部审核，未发信、未提交表单。请核对业务关联、发件身份和联系许可，收到拒绝后停止联系。']
    with (dest/'客户清单.csv').open('x',encoding='utf-8-sig',newline='') as f:
        table = csv.writer(f)
        table.writerow(['公司','官网','市场','客户类型','匹配理由','核对状态','优先邮箱','全部公开商务邮箱',
                        '对应职能','对应来源页','联系表单所在页','已核对页面','核对时间 UTC','说明','开发信主题','开发信正文'])
        for i,row in enumerate(report['companies'],1):
            def column(key):
                return '\n'.join(entry[key] for entry in row['emails'])
            values = [row['name'],row['url'],report['market'],report['audience'],row['reason'],row['label'],
                      row['email'],column('email'),column('role'),column('source'),'\n'.join(row['forms']),
                      '\n'.join(row['pages']),report['checkedAt'],row['note'],row['subject'],row['body']]
            table.writerow(map(csv_value,values))
            notes.extend([f'## {i}. '+md(row['name']),md(row['label']+' · '+row['note']), '官网　'+md(row['url'])])
            if row['reason']:
                notes.append('匹配理由　'+md(row['reason']))
            notes.extend(md(e['role']+'　'+e['email']+'　'+e['source']) for e in row['emails'])
            notes.extend('表单所在页　'+md(link) for link in row['forms'])
            if row['subject']:
                notes.extend(['**主题**　'+md(row['subject']),'**正文**',
                              '\n'.join('> '+md(line) for line in row['body'].split('\n'))])
    (dest/'开发信.md').write_text('\n\n'.join(notes)+'\n',encoding='utf-8')


HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>客户清单与开发信</title><style>
*{box-sizing:border-box}body{margin:0;background:#f6f8f8;color:#192928;font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:1080px;padding:38px 20px 80px;margin:auto}h1,h2,p{margin:0}h1{font-size:clamp(24px,4vw,36px);line-height:1.35;margin:6px 0 12px}h2{font-size:21px;line-height:1.4}
header{padding-bottom:18px}small,label,.muted{color:#546968;font-size:13px}header small{color:#087865;font-weight:650;letter-spacing:.04em}
nav{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:0 0 18px}nav input{flex:1 1 220px}
a{color:#076e5c;text-underline-offset:3px}button,input,textarea,select{font:inherit;color:inherit;max-width:100%;min-width:0;background:#fff;border:1px solid #cddbd9;border-radius:9px;padding:9px 12px}
button,select{cursor:pointer}button{font-size:14px;padding:8px 14px}button:hover{background:#e9f7f4}button.copy{background:#087865;color:white;border-color:transparent}button.copy:hover{background:#056454}
article{background:white;border-radius:16px;border:1px solid #e0e8e7;margin-bottom:18px;display:grid;grid-template-columns:minmax(0,35fr) minmax(0,65fr);overflow-wrap:anywhere;overflow:hidden}
aside,section{padding:24px;min-width:0}aside{background:#f0f6f5;border-right:1px solid #e0e8e7}aside p,aside ul{margin:12px 0}aside ul{list-style:none;padding:0}aside li{margin:10px 0}
.badge{display:inline-block;font-size:12px;font-weight:600;background:#e1e8e7;border-radius:5px;padding:3px 9px;color:#475857;margin-bottom:10px}
[data-status=email] .badge{background:#d4efe8;color:#036b56}[data-status=form] .badge{background:#e1e9fc;color:#265484}
[data-status=restricted] .badge{background:#ffe7da;color:#873607}
section input,textarea{width:100%;display:block;margin:5px 0 12px}textarea{min-height:278px;resize:vertical}section footer{display:flex;gap:10px;align-items:center;flex-wrap:wrap}output{color:#076e5c;font-size:13px}
:focus-visible{outline:3px solid #5dbbab;outline-offset:2px}article[hidden]{display:none}
@media(max-width:700px){main{padding:24px 12px}article{grid-template-columns:1fr}aside,section{padding:17px}aside{border:0}textarea{min-height:345px}}
</style></head><body><main>"""
TAIL = r"""</main><script>
const cards=[...document.querySelectorAll('article')],q=document.querySelector('#query'),filter=document.querySelector('select');
function apply(){
 let count=0;
 for(const card of cards){
   const match=card.querySelector('aside').textContent.toLowerCase().includes(q.value.trim().toLowerCase());
   card.hidden=!match||(filter.value&&filter.value!==card.dataset.status);
   if(!card.hidden)count++;
 }
 document.querySelector('#total').textContent=count?'显示 '+count+' 家':'没有匹配的公司';
}
q.oninput=filter.onchange=apply;
apply();
for(const c of cards){
 const title=c.querySelector('input'),body=c.querySelector('textarea'),out=c.querySelector('output');
 if(!body)continue;
 title.oninput=body.oninput=()=>out.textContent='修改仅保留在当前页面';
 c.querySelector('.copy').onclick=async()=>{
   const text=title.value+'\n\n'+body.value;
   try{await navigator.clipboard.writeText(text);out.textContent='已复制主题和正文';}
   catch{
     const tmp=document.createElement('textarea');
     tmp.value=text;c.querySelector('section').append(tmp);tmp.select();
     try{if(!document.execCommand('copy'))throw Error();tmp.remove();out.textContent='已复制主题和正文';}
     catch{out.textContent='请手动复制下方选中的文字';tmp.onblur=()=>tmp.remove();}
   }
 };
}
</script></body></html>"""


def render(report):
    esc = html.escape
    def link(url, label):
        return f'<a href="{esc(url)}" rel="noopener noreferrer" target="_blank">{esc(label)}</a>'
    counts = report['counts']
    parts = [HEAD, '<header><small>跨境营销　/　企业获客　·　'+report['market']+'</small>',
             '<h1>'+esc(report['product'])+' · 开发信</h1>',
             f'<p>{esc(report["audience"])}　·　{counts["total"]} 家企业　·　{counts["email"]} 家有商务邮箱　·　{counts["form"]} 家仅有表单</p>',
             '<p class="muted">待审草稿，未发信。请核对发件身份、联系方式用途和联系许可，收到拒绝后停止联系。修改后请复制保存。</p>',
             '</header><nav><input id="query" type="search" aria-label="搜索公司或邮箱" placeholder="搜索公司或邮箱">',
             '<select aria-label="按核对状态筛选"><option value="">全部状态</option>']
    parts.extend(f'<option value="{key}">{name} · {counts[key]}</option>' for key,name in STATUS.items())
    parts.append('</select><span id="total" aria-live="polite" class="muted"></span></nav>')
    for i,row in enumerate(report['companies'],1):
        parts.append(f'<article data-status="{row["status"]}"><aside><span class="badge">{row["label"]}</span>'
                     f'<h2>{i:02d}　{esc(row["name"])}</h2>'+link(row['url'],urlsplit(row['url']).hostname))
        if row['reason']:
            parts.append('<p>'+esc(row['reason'])+'</p>')
        parts.append('<ul>')
        for e in row['emails']:
            parts.append(f'<li><strong>{esc(e["email"])}</strong><br><small>{e["role"]}　'+
                         link(e['source'],'查看官网来源')+'</small></li>')
        for form in row['forms']:
            parts.append('<li>'+link(form,'查看官网联系表单')+'</li>')
        parts.append('</ul><p class="muted">'+esc(row['note'])+'</p></aside><section>')
        if row['subject']:
            parts.append('<label>主题<input value="'+esc(row['subject'])+'"></label>'
                         '<label>正文<textarea>'+esc(row['body'])+'</textarea></label>'
                         '<footer><button class="copy">复制开发信</button><output aria-live="polite"></output></footer>')
        else:
            parts.append('<h2>暂停联系</h2><p>保留官网和核对结果，未生成开发信。</p>')
        parts.append('</section></article>')
    return ''.join(parts)+TAIL


def run(payload, out):
    spec, companies, total = normalize(payload)
    dest = Path(out)
    if dest.is_symlink() or dest.exists():
        raise ValueError('请指定尚不存在的新输出目录。')
    dest.mkdir(mode=0o700,parents=True)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(scan,companies))
    for row in rows:
        row.update(draft(spec,row))
    counts = {k:sum(row['status']==k for row in rows) for k in STATUS}
    counts.update(input=total,total=len(rows),duplicates=total-len(rows),
                  addresses=sum(len(r['emails']) for r in rows),drafts=sum(bool(r['subject']) for r in rows))
    checked = dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    report = dict(**spec,checkedAt=checked,counts=counts,companies=rows,sent=False)
    write_text(report,dest)
    (dest/'打开客户.html').write_text(render(report),encoding='utf-8')
    (dest/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='核对公开商务邮箱和表单，生成本地待审开发信。不会发送。',allow_abbrev=False)
    parser.add_argument('--input',required=True,help='UTF-8 JSON 输入路径，或 - 从标准输入读取')
    parser.add_argument('--out',required=True,type=Path,help='尚不存在的新目录')
    args = parser.parse_args(argv)
    try:
        if args.input=='-':
            data = sys.stdin.buffer.read(MAX_INPUT+1)
        else:
            source = Path(args.input)
            if source.is_symlink() or not source.is_file():
                raise ValueError('请指定普通 JSON 文件。')
            with source.open('rb') as stream:
                data = stream.read(MAX_INPUT+1)
        if len(data)>MAX_INPUT:
            raise ValueError('输入超过 256 KB。')
        result = run(json.loads(data.decode('utf-8-sig')),args.out)
    except (ValueError, OSError, RecursionError) as exc:
        parser.exit(1,'未生成完整客户清单。'+str(exc)[:200]+'\n')
    print(args.out/'打开客户.html')
    print(json.dumps(result['counts'],ensure_ascii=False))
    return 0


if __name__=='__main__':
    sys.exit(main())
