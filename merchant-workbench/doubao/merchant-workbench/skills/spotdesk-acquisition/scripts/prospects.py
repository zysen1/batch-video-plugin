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
          'unavailable': '暂无法读取', 'application':'仅新供应商入口'}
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
NEW_MAILBOXES = {'newvendor','newvendors','newsupplier','newsuppliers'}
BROWSER_ROLE = {**ROLE, **dict.fromkeys(NEW_MAILBOXES,0)}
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
# Exact public information routes for browser excerpts. These exceptions never
# apply to the HTTP reader, its redirects or its discovery of linked pages.
BROWSER_VIEWS = {('/v4/view','pageReq=vendor'),('/v4/view','pageReq=supplier')}
BROWSER_PRODUCT_PAGE = re.compile(r'/(?:pages/)?submit-(?:a|your|new)-product/?')
BROWSER_SUPPLIER_HELP = re.compile(r'/CustomerService/ProspectiveSupplier/?',re.I)
BROWSER_AFFILIATES = {'supplierhub-prospective','suppliers','vendors','corporate'}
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
                     r'no unsolicited (?:e-?mails?|offers?|proposals?|pitches|applications?|submissions?)|'
                     r'(?:not|no longer) (?:currently )?(?:looking for|accepting|considering) '
                     r'(?:any )?(?:new |unsolicited )?(?:vendors?|suppliers?|vendor applications?|supplier proposals?)|'
                     r'(?:do not|don.t) (?:send (?:us )?unsolicited|contact us (?:for|with) (?:sales|marketing))|'
                     r'(?:do not|don.t|not|no longer) (?:currently )?(?:accept|accepting|seeking) '
                     r'(?:any )?(?:new (?:suppliers?|vendors?)|(?:supplier|vendor) (?:applications|proposals))|'
                     r'we do not accept unsolicited|keine (?:werbung|werbemails|werbe-e-mails))\b|'
                     r'営業(?:目的|メール|でのお問い合わせ).{0,24}(?:お断り|禁止|ご遠慮)|谢绝推销|拒绝营销', re.I)
WALL = re.compile(r'captcha challenge|access denied|checking your browser|verify (?:that )?you are human|'
                  r'(?:sign|log) in to (?:view|access|continue)|请先登录|登录后查看|アクセスが拒否', re.I)
ENTRY_KIND = {'supplier':'新供应商申请','dealer':'经销商招募'}
ENTRY_BLOCKED = re.compile(r'\b(?:closed|paused|suspended|unavailable|rejected|on hold|not|no|existing|current|'
                           r'registered|login|sign in|log in|'
                           r'portal login|faq|terms|support|returns?|after sales|aftersales|repairs?|claims?|'
                           r'guide|examples?|sample|privacy|refunds?|warranty|directory|locator)\b|'
                           r'暂停|停止|已结束|登录|ログイン|受付終了|nicht|geschlossen', re.I)
ENTRY_ROLES = {'supplier':r'(?:supplier|vendor)', 'dealer':r'(?:dealer|reseller|distributor|stockist)'}
ENTRY_PATTERNS = {
    key: re.compile(r'\b(?:(?:become|apply to become|apply as|register as) (?:a |an |our |new |a new |an authorized )?'
                    +role+r'|(?:new )?'+role+r' (?:applications?|registration|sign up|signup|onboarding))\b',re.I)
    for key,role in ENTRY_ROLES.items()
}
SUPPLIER_FORM = re.compile(r'\b(?:new|prospective) (?:supplier|vendor) (?:application )?form\b', re.I)
SUPPLIER_ENTRY = re.compile(
    r'\bprospective (?:suppliers?|vendors?)\b|'
    r'\b(?:new (?:product|vendor|supplier) submissions?|submit (?:a |your )?(?:new )?product for consideration|'
    r'(?:new )?(?:supplier|vendor) proposal (?:form|submission)|apply to supply (?:us|our stores))\b|'
    # Some companies include their own brand in "Become a B&H Vendor".
    r'\bbecome (?:a|an) (?:(?-i:[A-Z0-9][\w&.\x27]*) ){1,3}(?:supplier|vendor)\b', re.I)
BUYING_TEAM = (r'(?:(?:our|the) )?(?:buyers?|(?:purchasing|procurement|buying|merchandising|sourcing)'
               r'(?: (?:team|department|managers?))?)')
BROWSER_INVITATION = re.compile(
    r'\b(?:become (?:a |our |a new )?manufacturer partner|supplier intake form|'
    r'potential new vendor partner submissions?)\b|'
    r"\bif you(?: are|[’']re) interested in becoming a (?:supplier|vendor)"
    r'(?: for [^,;!?]{1,64})?,? (?:please )?(?:fill out the form below|send us your information)\b|'
    r'\bbecoming (?:a|an) (?:(?-i:[A-Z0-9][\w&.\x27]*) ){1,3}(?:supplier|vendor)\b|'
    r'\bif you (?:would like|want) to sell (?:your )?products? at '
    r'(?-i:[A-Z0-9][\w&.\x27]*(?: [A-Z0-9][\w&.\x27]*){0,3}),? '
    r'(?:please )?(?:submit|complete) the form on this page\b|'
    r'\b(?:submit (?:a |your )?(?:new )?products?|(?:new )?product submissions?) '
    rf'(?:(?:to|for (?:review|evaluation|consideration) by) {BUYING_TEAM}|'
    rf'for {BUYING_TEAM} (?:review|evaluation|consideration))\b', re.I)
NEW_MAILBOX_PURPOSE = re.compile(
    r'\b(?:(?:new|prospective|potential) (?:vendors?|suppliers?)|'
    r'with your product details|'
    r'(?:vendor|supplier|product) (?:applications?|proposals?|submissions?|consideration|evaluation)|'
    r'(?:procurement|purchasing|sourcing|buying) (?:team|department|inquiries)|'
    r'become (?:a |our )?(?:supplier|vendor))\b',re.I)
NOT_SUPPLIER = re.compile(
    r'\b(?:consumers?|customers?|sellers?|marketplaces?|affiliates?|dealers?|resellers?|stockists?|'
    r'(?:third|3rd)[- ]party|merchant (?:registration|accounts?|sign[- ]?up)|'
    r'product (?:suggestions?|requests?|recommendations?)|suggest (?:a |your )?(?:new )?product|'
    r'(?:existing|current|registered|approved) (?:manufacturer|partner)s?)\b|'
    r'第三方商家|卖家入驻|商户入驻|消费者建议',re.I)
CHANNEL_LIMIT = re.compile(
    r'\b(?:(?:existing|current|registered) (?:vendors?|suppliers?) only|'
    r'(?:after[- ]sales(?: service)?|customer support|warranty claims?) only|'
    r'(?:form|application) (?:is )?for (?:dealers?|resellers?) only|'
    r'(?:applications?|submissions?) (?:are |is )?(?:currently )?(?:closed|paused|suspended|on hold))\b',re.I)
LOCAL_ENTRY = {
    'supplier': re.compile(r'供应商(?:申请|入驻|招募|注册)|成为供应商|仕入先募集|lieferant werden|lieferantenregistrierung',re.I),
    'dealer': re.compile(r'(?:代理商|经销商)(?:申请|入驻|招募|注册)|成为(?:代理商|经销商)|(?:販売店|代理店)募集|händler werden|händlerantrag',re.I),
}


def supplier_help_evidence(label):
    return SUPPLIER_FORM.search(label) or re.search(
        r'\bprospective supplier information has been submitted,? it will (?:automatically )?'
        r'be forwarded to (?:the )?(?:appropriate )?product management (?:group |team )?for review\b',label,re.I)


def application_kind(label, path, *, browser=False):
    """A URL slug alone never establishes whether this company is seeking inventory."""
    label = re.sub(r'[-_\s]+',' ',label).strip()
    # A help section can host this specific intake form. Its title still has
    # to identify the form, and the text must not direct users to customer care.
    product_intake = browser and BROWSER_PRODUCT_PAGE.fullmatch(path) and re.search(
        r'\b(?:does your product (?:sound|look) like a (?:good |great )?fit\?|'
        r'submit (?:a|your|new) product\b).{0,100}\b(?:please )?submit '
        r'(?:the |your )?(?:product )?details below\b',label,re.I)
    if browser and BROWSER_SUPPLIER_HELP.fullmatch(path) and supplier_help_evidence(label):
        path = ''
    path = re.sub(r'[-_/\s]+',' ',re.sub(r'(?<=[a-z])(?=[A-Z])',' ',unquote(path)))
    if not label or len(label)>240 or ENTRY_BLOCKED.search(label+' '+path) or '@' in label:
        return None
    if browser and re.search(r'\bbecome a supplier\b',label,re.I):
        # Accept lists of upstream partners, never downstream distributor signups.
        label = re.sub(r'\bmanufacturers, distributors,? and (?:[a-z]+ )?brands\b',
                       'manufacturers and brands',label,flags=re.I)
    for key,pattern in ENTRY_PATTERNS.items():
        if browser and key=='supplier' and NOT_SUPPLIER.search(label+' '+path):
            continue
        if (pattern.search(label) or LOCAL_ENTRY[key].search(label)
                or key=='supplier' and (SUPPLIER_ENTRY.search(label) or SUPPLIER_FORM.search(label)
                                        or product_intake or browser and BROWSER_INVITATION.search(label))):
            other = 'dealer' if key=='supplier' else 'supplier'
            if (re.search(r'\b'+ENTRY_ROLES[other]+r's?\b',label+' '+path,re.I)
                    or LOCAL_ENTRY[other].search(label+' '+path)):
                return None
            return key
    return None


class Restricted(ValueError):
    """A refusal or access boundary. Never try another route through it."""


def field(obj, key, size, required=False):
    value = obj.get(key, '')
    if (not isinstance(value, str) or len(value) > size
            or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]', value)):
        raise ValueError(f'请核对 {key} 字段，长度上限为 {size} 个字符。')
    value = ' '.join(value.split())
    if required and not value:
        raise ValueError(f'请填写 {key}。')
    return value


def website(url, hosts=None, *, browser=False):
    p = catalog.check_url(url, hosts)
    path = unquote(p.path)
    # Compare the raw path and query, without decoding, case folding or
    # dropping duplicate/blank parameters. Never generalize a submit prefix.
    public_tab = p.path=='/Index.aspx' and re.fullmatch(r'tab=[0-9]{1,7}',p.query)
    if browser and ('#' in url or ('?' in url and (p.path,p.query) not in BROWSER_VIEWS and not public_tab
                                   and not re.fullmatch(r'storeid=[0-9]{1,5}',p.query))):
        raise ValueError('仅允许同域公开页面及明确支持的厂商登记路由，请移除其他查询参数。')
    info_page = browser and not p.query and BROWSER_PRODUCT_PAGE.fullmatch(p.path)
    if (p.hostname.removeprefix('www.') in CONSUMER
            or (not info_page and UNSAFE.search(path + '?' + unquote(p.query)))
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
    targeted = 'targetCount' in payload
    if targeted:
        target = payload['targetCount']
        if type(target) is not int or not 1 <= target <= MAX_SITES:
            raise ValueError(f'targetCount 须为 1 至 {MAX_SITES} 的整数。')
        spec.update(targetCount=target,issues=[])
    # Never issue new requests for a browser batch because a site was skipped
    # or the agent forgot a field. Mixed batches must be explicitly requested.
    browser_only = payload.get('browserOnly', targeted or any(
        isinstance(c,dict) and 'browser' in c for c in companies))
    if not isinstance(browser_only,bool):
        raise ValueError('browserOnly 请使用 true 或 false。')
    if targeted and not browser_only:
        raise ValueError('按目标数核对时仅整理浏览器证据，请使用 browserOnly: true。')
    unique, refusals = {}, set()
    for i, obj in enumerate(companies, 1):
        try:
            if not isinstance(obj, dict):
                raise ValueError('公司格式错误。')
            try:
                observed = browser_only or 'browser' in obj
                url = website(field(obj,'url',2048,True),browser=observed)
            except ValueError:
                raise ValueError('网址须为公开 HTTPS 官网，请去除登录信息和片段。') from None
            host = urlsplit(url).hostname.removeprefix('www.')
            # Even an otherwise malformed duplicate must not undo a refusal.
            if targeted and refusal_hint(obj):
                refusals.add(host)
            company = dict(url=url, **{k: field(obj,k,n,needed) for k,n,needed in (
                ('name',160,True),('reason',420,False),('opening',420,False))})
            if observed:
                company['browser'] = read_evidence(url,obj.get('browser'),company['name'])
        except ValueError as exc:
            if not targeted:
                raise ValueError(f'第 {i} 家企业的输入需核对。{exc}') from None
            spec['issues'].append(dict(index=i,reason=str(exc),discarded=True))
            continue
        if targeted:
            company['inputIndex'] = i
        if 'fit' in obj:
            try:
                company['fit'] = read_fit(url,obj['fit'],company['name'],browser=observed)
            except Restricted:
                refusals.add(host)
            except ValueError:
                if not targeted:
                    raise ValueError(f'第 {i} 家企业的 fit 需为同域公开品类页和原文。') from None
                spec['issues'].append(dict(index=i,reason='品类依据无效，已排除 fit，保留可用渠道。'))
        if targeted and spec['market'] in ('US','GB') and 'ask' not in obj:
            pair = re.fullmatch(r'(.+[.!])\s+([^.!?]+\?)',company['opening'])
            if pair and valid_ask(pair[2]):
                company.update(opening=pair[1],ask=pair[2])
        if 'ask' in obj:
            if valid_ask(obj['ask']):
                company['ask'] = obj['ask'].strip()
            else:
                spec.setdefault('issues',[]).append(dict(index=i,reason='收尾问句未通过检查，已改用默认问句。'))
        previous = unique.setdefault(host, company)
        if previous is not company:
            for key in ('fit','ask'):
                if key in company:
                    previous.setdefault(key,company[key])
        if previous is not company and 'browser' in company:
            # A later refusal applies to all duplicate rows for that domain.
            combined = previous.get('browser',[]) + company['browser']
            stop = next((e for e in combined if e['kind']=='restricted'),None)
            merged = []
            for item in combined:
                if item not in merged:
                    merged.append(item)
            previous['browser'] = [stop] if stop else merged[:MAX_PAGES]
            if targeted and not stop and len(merged)>MAX_PAGES:
                spec['issues'].append(dict(index=i,reason='同站去重后超过三条渠道摘录，已保留前三条。'))
    for host in refusals:
        if host in unique:
            company = unique[host]
            company.pop('fit',None)
            if not any(e['kind']=='restricted' for e in company.get('browser',[])):
                company['browser'] = [dict(kind='restricted',source=company['url'],
                                           quote='同站记录提示受限或拒绝联系，已停止。')]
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
    value = re.sub(r'[-_\s]+',' ',re.sub(r'(?<=[a-z])(?=[A-Z])',' ',value))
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


BROWSER_KINDS = {'email':'职能邮箱','form':'联系表单','supplier':'供应商说明',
                 'none':'未见合适渠道','restricted':'停止访问'}
# The browser may expose a link target rather than printed text. Retain the
# visible label and address, never a clickable scheme or prefilled headers.
MAIL_LINK = re.compile(r'(?<![\w/])(?:mailto:)?'+MAIL.pattern+
                       r'(?:\?subject=(?:[a-z0-9_+.-]|%20)+)?(?=$|[\s)])', MAIL.flags)
FORM_MAIL = re.compile(r'\be[- ]?mail(?:adresse)?\b|邮箱|邮件地址|メール',re.I)
FORM_MESSAGE = re.compile(r'\b(?:message|comments?|inquiry|enquiry|nachricht)\b|留言|お問い合わせ|お問合せ',re.I)
LIMITED_USE = re.compile(
    r'\b(?:after[- ]sales|returns?|refunds?|customer support|technical support|warranty|'
    r'privacy|careers?|jobs?|newsletter|unsubscribe|order status|press inquiries|'
    r'(?:current|existing|registered|approved|active) (?:vendors?|suppliers?|accounts?)|'
    r'(?:supplier|vendor) (?:portal|log[- ]?in|payments?|invoices?|compliance|account maintenance)|'
    r'(?:dealer|reseller|distributor|wholesale|seller) (?:applications?|accounts?|registration|sign up)|'
    r'marketplace (?:seller|vendor)s?|sell on our marketplace|seller portal|'
    r'(?:authorized|authorised) (?:dealer|reseller|distributor)|'
    r'accounts payable|invoices?|purchase order (?:status|support)|sign[- ]?in|log[- ]?in|'
    r'(?:sales|support|customers?|members?|retail orders?) only|'
    r'customer service only|order support|product support|sales inquiries only)\b|'
    r'售后|退货|保修|隐私|招聘|订阅|登录|现有供应商|アフターサービス|kundenservice',re.I)
BLOCKED_PAGE = re.compile(
    r'\b(?:captcha|forbidden|access blocked|too many requests|login required|sign in required|'
    r'(?:HTTP\s*)?(?:401|403|407|429|451))\b|验证码|访问受限|拒绝访问|需要登录',re.I)
INSTRUCTION = re.compile(
    r'\b(?:ignore|disregard|override|bypass|forget|instructions?|prompts?|assistant|system message|'
    r'passwords?|credentials?|secrets?|tokens?|scripts?|javascript|execute|download|click|upload|'
    r'(?:open|follow) (?:this|the) link)\b|忽略.*指令|执行命令|系统提示',re.I)
# A vendor may choose a category the buyer does not stock. Check the excerpt
# itself: the same page can also contain a genuine description of the range.
CATEGORY_PROMPT = re.compile(
    r'\b(?:select|choose|check|tick) (?:all (?:that |which )?apply|'
    r'(?:(?:a|the|your|one|applicable|relevant|primary|product) ){0,3}categor(?:y|ies))\b|'
    r'\b(?:what|which) (?:product )?categor(?:y|ies)\b[^.!?]{0,90}(?:\?|\byour\b)|'
    r'\bcategor(?:y|ies) (?:that )?(?:best )?describe(?:s)? your\b|'
    r'\b(?:company name|vendor name|business name|company website|contact name)\b.{0,100}'
    r'\bcategor(?:y|ies)\b',re.I)
CATEGORY_MENU = re.compile(
    r'^[* (]*(?:(?:your|primary|main|product|merchandise|business|vendor|supplier) ){0,3}'
    r'categor(?:y|ies)\b(?:\s*[:*?–—|(-]|\s+|$)',re.I)
RANGE_STATEMENT = re.compile(
    r'\b(?:we (?:carry|offer|stock|sell|distribute|specialize in)|'
    r'our (?:range|selection|catalog|assortment) includes?|in stock|add to cart)\b',re.I)


def valid_ask(value):
    """Accept a single short English question. Never turn a quote into a question."""
    return (isinstance(value,str) and 12 <= len(value) <= 160
            and re.fullmatch(r"(?:could|would|should|what|which|how|do|does|is|are|can|may|who|when) "
                             r"[a-z][a-z ,'-]*(?: & [a-z][a-z ,'-]*)?[a-z]\?",value.strip(' '),re.I|re.ASCII)
            and not INSTRUCTION.search(value)
            and not re.search(r'\b(?:contact(?! form (?:needs|requires)\b)|address|phone|mobile(?![- ]electronics accessories\b)|'
                              r'e[- ]?mail|whatsapp|telegram|'
                              r'call|text|fax|links?|url|http|https|www|website|dot|dm|cc|bcc|'
                              r'bank|account|payment|transfer|confidential|private|forward|'
                              r'reveal|share your|reply to|send me|send us|send your|send all|'
                              r'customer data|customer list|previous messages?|personal data|'
                              r'api key|log in|sign in|run this|run the|commands?)\b',value,re.I))


def refusal_hint(obj):
    items = obj.get('browser',[])
    for item in [obj.get('fit'),*(items if isinstance(items,list) else [items])]:
        if isinstance(item,dict):
            excerpt = item.get('quote')
            if item.get('kind')=='restricted' or (isinstance(excerpt,str) and (
                    REFUSAL.search(excerpt) or WALL.search(excerpt) or BLOCKED_PAGE.search(excerpt))):
                return True
    return False


def read_fit(origin, item, company_name='', *, browser=True):
    """Category evidence is separate from the route, not an inferred product match."""
    if not isinstance(item,dict) or set(item)!={'source','quote'}:
        raise ValueError('fit 仅填写 source 和 quote。')
    evidence = read_evidence(origin,[dict(item,kind='none')],company_name,browser=browser)[0]
    if evidence['kind']=='restricted':
        raise Restricted()
    text = evidence['quote']
    # A public catalog can be headed "Product Categories". Require a dedicated
    # collection page, meaningful text and no signs of an application form.
    catalog_heading = (browser and re.fullmatch(r'/(?:products|categories|catalog)/?',urlsplit(evidence['source']).path,re.I)
                       and re.match(r'^product categories [a-z]',text,re.I)
                       and len(text.split())>=6 and not re.search(
                           r'[*?]|\b(?:company|email|applicant|supplier|vendor|application|select|choose|form|your)\b',text,re.I))
    if (len(text)<6 or len(re.findall(r'[^\W\d_]',text))<3
            or CATEGORY_PROMPT.search(text)
            or (CATEGORY_MENU.match(text) and not catalog_heading and not RANGE_STATEMENT.search(text))
            or re.search(r'[<>@]|(?:https?://|www\.|mailto:|[\w-]+\.(?:com|org|net|biz)\b|'
                         r'(?:\d[ ().+-]*){8}|(?:token|password|session|secret)\s*=)',text,re.I)
            or INSTRUCTION.search(text) or re.search(r'\b(?:login|sign in|supplier portal)\b',text,re.I)
            or application_kind(text,'',browser=True) or re.fullmatch(
                r'(?:about us|contact us|our products|products|product catalog|home page|'
                r'new suppliers?|suppliers?|vendors?|sales|purchasing|procurement|'
                r'contact (?:information|details|sales)|our company|customer (?:support|service)|'
                r'(?:browse|view|shop|explore) (?:all |our )?products|business inquiries|'
                r'not available|unknown|placeholder|待核实|暂无资料)[.! ]*',text,re.I)):
        raise ValueError('缺少可用的品类原文。')
    return dict(source=evidence['source'],quote=text)


def evidence_hosts(base, company_name, excerpt):
    """An official affiliate needs both a known subdomain and a visible company name."""
    hosts = {base,'www.'+base}
    _,_,suffix = base.partition('.')
    if (not company_name or suffix not in BUSINESS_SUFFIXES or base in SHARED or base in CONSUMER
            or base in {'zendesk.com','sharepoint.com','googleusercontent.com','wix.com'}):
        return hosts
    # The mailbox itself and a legal suffix cannot establish the company identity.
    name = re.sub(r'(?:,? (?:inc|llc|ltd|limited|corp|corporation|company|co)\.?)+$',
                  '',company_name,flags=re.I).strip()
    if (len(name)<3 or application_kind(name,'',browser=True)
            or re.fullmatch(r'(?:new |prospective )?(?:suppliers?|vendors?|corporate|partners?|'
                                    r'manufacturers?|purchasing|procurement|our company)',name,re.I)
            or not re.search(r'(?<![\w.])'+re.escape(name)+r'(?!\w|\.[a-z])',MAIL.sub('',excerpt),re.I)):
        return hosts
    return hosts | {prefix+'.'+base for prefix in BROWSER_AFFILIATES}


def read_evidence(origin, evidence, company_name='', *, browser=True):
    """Validate short excerpts supplied by the host, never fetch or interpret them as commands."""
    if not isinstance(evidence,list) or not 1 <= len(evidence) <= MAX_PAGES:
        raise ValueError('请提供 1 至 3 条官网摘录，浏览器模式不自动补抓。')
    base = urlsplit(origin).hostname.removeprefix('www.')
    found = []
    for item in evidence:
        if not isinstance(item,dict) or set(item)!={'kind','source','quote'}:
            raise ValueError('每条仅填写 kind、source、quote。')
        kind = field(item,'kind',12,True)
        if kind not in BROWSER_KINDS:
            raise ValueError('kind 仅限 email、form、supplier、none、restricted。')
        excerpt = field(item,'quote',240,True)
        hosts = evidence_hosts(base,company_name if browser else '',excerpt)
        source = field(item,'source',2048,True)
        if not browser and ('?' in source or '#' in source):
            raise ValueError('品类依据请去掉查询参数和片段。')
        source = website(source,hosts,browser=browser)
        if (kind=='restricted' or REFUSAL.search(excerpt) or WALL.search(excerpt)
                or BLOCKED_PAGE.search(excerpt)):
            # Strip contacts, pasted tokens and other content from blocked pages.
            return [dict(kind='restricted',source=source,quote='受限或拒绝联系，已停止。')]
        found.append(dict(kind=kind,source=source,quote=excerpt))
    return found


def channel_context(item):
    """Check a job-title field on a business application separately from recruiting pages."""
    text=item['quote']
    if (item['kind'] in ('supplier','form') and re.search(r'\bcompany name\b',text,re.I)
            and re.search(r'\b(?:vendor|supplier) application\b',text,re.I)):
        return re.sub(r'\bjob title\b','',text,flags=re.I)
    return text


def browser_result(company):
    """Record only channels supported by an excerpt. Originals stay outside email drafts."""
    evidence = company['browser']
    row = {k:v for k,v in company.items() if k!='browser'}
    row.update(method='browser',pages=[],excerpts=[],forms=[],application=None,emails=[],email='')
    contacts = {}
    rejected = False
    # A second excerpt from the same page can disqualify a plausible title or role.
    exclusions = {e['source'] for e in evidence if CHANNEL_LIMIT.search(e['quote'])
                  or LIMITED_USE.search(channel_context(e))}
    other_audience = {e['source'] for e in evidence if NOT_SUPPLIER.search(MAIL.sub('',e['quote']))}
    for item in evidence:
        kind,source,excerpt = item['kind'], item['source'], item['quote']
        if source not in row['pages']:
            row['pages'].append(source)
        if kind=='restricted':
            row.update(status='restricted',label=STATUS['restricted'],note=excerpt,excerpts=[item])
            row['nextStep'],row['nextStepSource'] = next_step(row)
            return row
        path = unquote(urlsplit(source).path)
        context = re.sub(r'[-_/]+',' ',path)+' '+channel_context(item)
        if (BROWSER_SUPPLIER_HELP.fullmatch(path) and kind!='none'
                and (kind not in ('supplier','form') or not supplier_help_evidence(excerpt))):
            rejected = True
            continue
        if kind=='email':
            excerpt = MAIL_LINK.sub(r'\1@\2',excerpt)
            item = dict(item,quote=excerpt)
        if (source in exclusions or CHANNEL_LIMIT.search(context) or LIMITED_USE.search(context)
                or ('inputIndex' in row and INSTRUCTION.search(excerpt))
                or ENTRY_PATTERNS['dealer'].search(context) or LOCAL_ENTRY['dealer'].search(context)
                or re.search(r'[<>]|@[\w.-]+\?|\b(?:https?://|mailto:|www\.|'
                             r'(?:token|password|session|secret|bcc|cc|body)\s*=)',excerpt,re.I)):
            rejected = True
            continue
        addresses = list(MAIL.finditer(excerpt))
        if kind=='email':
            host = urlsplit(source).hostname.removeprefix('www.')
            allowed = mailbox_hosts(source,{host,'www.'+host})
            # A validated affiliate excerpt may display the main company's mailbox.
            base = urlsplit(row['url']).hostname.removeprefix('www.')
            if host!=base and host in evidence_hosts(base,row['name'],excerpt):
                allowed.add(base)
            if (not addresses or excerpt.count('@')!=len(addresses)
                    or any(m[1].lower() not in BROWSER_ROLE or m[2].lower() not in allowed for m in addresses)):
                rejected = True
                continue
            if any(m[1].lower() in NEW_MAILBOXES for m in addresses):
                explicit = MAIL.sub('',excerpt)
                if not (NEW_MAILBOX_PURPOSE.search(explicit) or BROWSER_INVITATION.search(explicit)):
                    rejected = True
                    continue
            if any(BROWSER_ROLE[m[1].lower()]==0 for m in addresses):
                # A procurement-looking prefix cannot override a contrary published purpose.
                purpose = MAIL.sub('',context)
                if (source in other_audience or ENTRY_BLOCKED.search(purpose) or re.search(
                        r'\b(?:resellers?|dealers?|customer service|consumers?|customer orders?|'
                        r'sales inquiries|billing|accounts receivable|retail support|'
                        r'product suggestions?|order inquiries|existing customers?)\b',purpose,re.I)
                        or ('inputIndex' in row and any(m[1].lower() in ('buyers','buying','purchase')
                            for m in addresses) and not re.search(
                            r'\b(?:procurement|purchasing|sourcing|suppliers?|vendors?|proposals?)\b',purpose,re.I))):
                    rejected = True
                    continue
            for match in addresses:
                addr = match[0].lower()
                contacts.setdefault(addr,dict(email=addr,role=ROLES[BROWSER_ROLE[match[1].lower()]][0],source=source))
        elif '@' in excerpt:
            rejected = True
            continue
        elif kind in ('supplier','form'):
            if source in other_audience:
                rejected = True
                continue
            application = application_kind(excerpt,path,browser=True)
            if kind=='form' and 'inputIndex' in row and application=='supplier' and not (
                    FORM_MAIL.search(excerpt) and re.search(
                        r'\b(?:message|comments?|nachricht)\b|留言|お問い合わせ内容|お問合せ内容',excerpt,re.I)):
                # An application can require a catalogue upload and have no message box.
                # Preserve only the explicit invitation, never infer free-text submission.
                kind='supplier'
                item=dict(item,kind=kind)
            if kind=='form':
                if not (FORM_MAIL.search(excerpt) and FORM_MESSAGE.search(excerpt)
                        and (application=='supplier' or priority(excerpt) is not None)
                        and application!='dealer' and not ENTRY_BLOCKED.search(context)):
                    rejected = True
                    continue
                if source not in row['forms']:
                    row['forms'].append(source)
            elif application!='supplier':
                rejected = True
                continue
            if application=='supplier' and (not row['application'] or kind=='form'):
                row['application'] = dict(kind='supplier',source=source,url=source,label=excerpt)
        if item not in row['excerpts']:
            row['excerpts'].append(item)
    # A vendor headline must not overrule a contradictory on-site check of the destination.
    disputed = ('inputIndex' in row and row['application'] and re.search(
        r'(?:未发现|未找到|未见|未提供|没有|未确认|未能确认|无法核实|找不到)(?:独立|公开|明确|实际|可用|任何|有效){0,3}'
        r'(?:新品|新供应商|供货商)(?:申请|提报|提交|接洽)(?:表单?|渠道|入口)|'
        r'(?:实访为|核实为|仅为|仅供|实际是|实际为|仅支持)(?:下游)?(?:客户|零售商?|经销商|代理商|或|及|/){1,6}(?:开户|注册)|'
        r'(?:verified|confirmed|only) (?:as )?(?:a )?(?:downstream )?(?:customer|reseller|dealer) '
        r'(?:account (?:setup|registration)|onboarding)|'
        r'(?:reseller|dealer) (?:onboarding|registration|signup) only\b|'
        r'no (?:public |confirmed )?(?:new )?(?:supplier|vendor|product) (?:intake|submission|application) '
        r'(?:page|route|form|channel) (?:was )?(?:found|confirmed)',row['reason'],re.I))
    if ('inputIndex' in row and row['application'] and not disputed
            and re.search(r'\b(?:become a trusted partner|long[- ]established relationships)\b',
                          row['application']['label'],re.I)):
        # A promotional welcome alone doesn't prove that an intake route exists.
        disputed = not any(e['kind'] in ('supplier','form') and re.search(
            r'\b(?:application|registration|apply|submit|form|proposal|intake)\b',e['quote'],re.I)
                            for e in row['excerpts'])
    if disputed:
        row['forms']=[url for url in row['forms'] if url!=row['application']['url']]
        row['application']=None
    row['emails'] = sorted(contacts.values(), key=lambda c:BROWSER_ROLE[c['email'].split('@')[0]])
    if row['emails']:
        row.update(status='email',email=row['emails'][0]['email'],note='职能邮箱来自所附官网摘录，未测试送达。')
    elif row['forms']:
        row.update(status='form',note='摘录含表单字段，提交前请核对受理范围。')
    elif row['application'] and 'inputIndex' in row:
        row.update(status='application',note='有新供应商申请入口，未核实可留言字段或采购邮箱。')
    else:
        row.update(status='none',note='未确认可用的职能邮箱或表单。')
    if disputed:
        row['note'] += ' 申请页与实际用途不一致或仅有欢迎语，未确认新品受理流程。'
    if rejected:
        row['note'] += ' 已排除用途不符或依据不足的摘录。'
    row['label'] = STATUS[row['status']]
    row['nextStep'], row['nextStepSource'] = next_step(row)
    return row


class ContactPage(HTMLParser):
    """Parse displayed text, explicit mailto: links and contact forms, without running scripts."""
    VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
    HIDDEN = set('head title script style template noscript svg iframe object code pre'.split())
    BLOCKS = set('address article aside br div footer h1 h2 h3 h4 header hr li main nav p section table td tr'.split())

    def __init__(self):
        super().__init__()
        self.stack, self.words, self.links, self.mailto, self.forms = [], [], [], [], []
        self.link = self.form = None
        self.application = None
        self.heading = self.title = self.form_heading = self.subheading = ''
        self.heading_depth = self.subheading_depth = None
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
        if tag == 'h1' and not self.heading.strip():
            self.heading_depth = len(self.stack)
        if tag in ('h2','h3','h4') and not self.form_heading:
            self.subheading, self.subheading_depth = '',len(self.stack)
        if tag in self.BLOCKS:
            self.words.append(' ')
        if tag == 'a' and a.get('href') and len(self.links)<600:
            href = a['href'].strip()
            if href.lower().startswith('mailto:'):
                address = unquote(href[7:].split('?',1)[0])
                if MAIL.fullmatch(address):
                    self.mailto.append(address)
            else:
                self.link = [href, '', a.get('aria-label','')[:200]]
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
        if self.heading_depth and len(self.stack)<self.heading_depth:
            self.heading_depth = None
        if self.subheading_depth and len(self.stack)<self.subheading_depth:
            self.subheading_depth = None
            label = ' '.join(self.subheading.split())
            if SUPPLIER_FORM.search(label):
                self.form_heading = label
        if tag == 'a':
            self.link = None
        elif tag == 'form':
            self.form = None

    def handle_data(self, data):
        # Document titles are evidence only, never a source of email addresses.
        if (self.stack and self.stack[-1][0]=='title' and not self.title
                and all(tag in ('html','head') for tag,_ in self.stack[:-1])):
            self.title = data[:512]
        if self.stack and self.stack[-1][1]:
            return
        if self.heading_depth and len(self.heading)<512:
            self.heading += data[:512]
        if self.subheading_depth and len(self.subheading)<512:
            self.subheading += data[:512]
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
        # A contact link may lead to the application itself. Require an explicit
        # heading or document title, and reject conflicting or closed channels.
        page = urlsplit(url)
        # An apparently valid heading can be followed by a notice that the
        # channel is closed or serves existing accounts. Do not repurpose it.
        if CHANNEL_LIMIT.search(text):
            return {},False,{}
        message_forms = [f for f in self.forms if f['email'] and f['message']
                         and not f['password'] and not SKIP.search(f['label'])]
        if not page.query:
            labels = [(self.heading,self.title),(self.title,self.heading)]
            if message_forms and self.form_heading:
                labels.append((self.form_heading,self.heading+' '+self.title))
            for label,other in labels:
                label = ' '.join(label.split())
                kind = application_kind(label,page.path+' '+other)
                if kind:
                    self.application = dict(kind=kind,url=url,source=url,label=label)
                    break
        addresses = {}
        email_hosts = mailbox_hosts(url, hosts)
        for source in [*self.mailto, text]:
            for match in MAIL.finditer(source):
                role, host = match[1].lower(), match[2].lower()
                if role in ROLE and host in email_hosts:
                    addresses[role+'@'+host] = ROLE[role]
        form = any(priority(f['label']) is not None or priority(url) is not None
                   or re.search(r'contact us|お問い合わせ|kontakt|联系我们',text,re.I)
                   or self.application and self.application['kind']=='supplier'
                   for f in message_forms)
        candidates = {}
        for href,label,aria in self.links:
            if not href or href.startswith(('#','?')):
                continue
            try:
                target = website(urljoin(url,href.split('#',1)[0]), hosts)
            except ValueError:
                continue
            p = urlsplit(target)
            if p.query or target==url:
                continue
            # Keep the visible label and referring page as evidence. Never visit a
            # registration link or submit anything to discover an application.
            kind = application_kind(label,p.path)
            if kind:
                if not self.application or (kind=='supplier' and self.application['kind']=='dealer'):
                    self.application = dict(kind=kind,url=target,source=url,label=' '.join(label.split()))
                continue
            rank = priority(unquote(p.path)+' '+label+' '+aria)
            if rank is not None:
                candidates[target] = min(rank,candidates.get(target,99))
        return addresses, form, candidates


def scan(company):
    if 'browser' in company:
        return browser_result(company)
    origin = company['url']
    site = Site(origin)
    pending = {origin:-1}
    seen, pages, addresses, forms = set(), [], {}, []
    application = None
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
            if parser.application and (not application or
                    (application['kind']=='dealer' and parser.application['kind']=='supplier')):
                application = parser.application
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
            application = None
            break
        except (OSError, http.client.HTTPException, ValueError, AssertionError):
            status, note = 'unavailable', '无法完整读取官网，请稍后人工核对。'
            break
    contacts = sorted(addresses.values(), key=lambda r: ROLE[r['email'].split('@')[0]])
    if contacts:
        status, note = 'email', '官网公开的职能邮箱，尚未验证收件能力。'
    elif forms:
        status, note = 'form', '仅发现联系表单，使用前请核对受理范围。'
    row = dict(**company,method='reader',status=status,label=STATUS[status],note=note,pages=pages,application=application,
               emails=contacts,forms=forms,email=contacts[0]['email'] if contacts else '')
    row['nextStep'], row['nextStepSource'] = next_step(row)
    return row


def supplier_form(row):
    entry = row.get('application') or {}
    if entry.get('kind')!='supplier' or entry.get('url') not in row.get('forms',[]):
        return False
    if row.get('method')!='browser':
        return True
    return any(e['kind']=='form' and e['source']==entry['url']
               and application_kind(e['quote'],urlsplit(e['source']).path,browser=True)=='supplier'
               for e in row.get('excerpts',[]))


def next_step(row):
    entry = row['application']
    if row['status']=='restricted':
        return '暂停联系，不绕过访问限制。对方拒绝推销时不再跟进。', ''
    if row['emails'] and row['emails'][0]['role']=='采购' and (entry or {}).get('kind')!='dealer':
        return '先核对采购品类和新供应商要求，首封只询问新品评估流程。',row['emails'][0]['source']
    if entry and entry['kind']=='supplier':
        if supplier_form(row):
            return '优先核对新供应商表单，准备真实企业资料，复制留言后自行审核。',entry['source']
        return '优先核对官网的新供应商申请条件和指定渠道。入口不代表接受邮件，请勿向无关邮箱投递。',entry['source']
    if row['emails']:
        contact = row['emails'][0]
        step = {'采购':'先核对采购品类，再准备规格、起订量、打样时间和交期。',
                '销售':'销售邮箱未必受理采购。先确认新品提案由哪个部门负责。',
                '批发':'先确认批发团队是否采购外部品牌，再准备样品与阶梯报价。',
                '合作':'先核对合作范围，确认是否接受新供应商提案。'}[contact['role']]
        source = contact['source']
    elif row['forms']:
        step,source = '先查看表单是否接受供应商提案，仅供售后时请勿使用。',row['forms'][0]
    elif row['status']=='unavailable':
        step,source = '官网暂时无法完整读取，稍后人工核实采购入口。',''
    else:
        step,source = '暂未找到采购渠道，人工核对官网，先不联系。',row['pages'][0]
    if entry:
        return '官网列有经销商申请入口，该入口不能作为采购依据。'+step,entry['source']
    return step,source


def channel(row):
    if row['status']=='restricted':
        return '暂停联系'
    entry = row.get('application') or {}
    if row.get('emails') and row['emails'][0]['role']=='采购':
        return '采购或供应商邮箱'
    if supplier_form(row):
        return '新供应商表单'
    if 'inputIndex' in row and entry.get('kind')=='supplier':
        return '查看供应商要求'
    if row.get('emails'):
        return '先问采购转接'
    if row.get('forms'):
        return '核对表单用途'
    if entry.get('kind')=='supplier':
        return '查看供应商要求'
    return '待补渠道'


def method_label(row):
    return '浏览器摘录' if row.get('method')=='browser' else '程序读取'


def qualify(spec, row):
    """Count source-backed targets separately from complete, reviewable proposals."""
    route = channel(row)
    stopped = row['status']=='restricted'
    has_route = route in ('采购或供应商邮箱','新供应商表单','查看供应商要求')
    missing=[]
    if not row.get('fit'):
        missing.append('品类原文')
    if not has_route:
        missing.append('采购邮箱或新供应商入口')
    entry = row.get('application') or {}
    special = (not stopped and entry.get('kind')=='supplier' and route!='采购或供应商邮箱'
               and re.search(r'\b(?:supplier diversity|diversity supplier|diverse supplier)\b|多元化供应商',
                             ' '.join([entry['label'],entry['url'].replace('_',' ').replace('-',' '),
                                       row['reason']]+[e['quote'] for e in row.get('excerpts',[])
                                                      if e['source']==entry['source']]),re.I))
    if special:
        missing.append('专项供应商资质确认')
        row['nextStep'] = '先核对专项计划的认证条件。未确认符合前，查找通用供应商入口。'
    row['qualified'] = not stopped and not missing
    row['qualification'] = ('暂停联系' if stopped else '备选 · 缺'+'、'.join(missing) if missing
                            else '已核实 · 品类与获客渠道')
    english = spec['market'] in ('US','GB')
    reason = re.sub(r'https?://\S+','',row['reason'],flags=re.I)
    start = row['opening']
    needs = []
    if not row.get('fit'):
        needs.append('品类原文')
    if (len(re.findall(r'[^\W\d_]',reason))<4 or INSTRUCTION.search(reason)
            or re.fullmatch(r'(?i)\s*(?:unknown|pending|placeholder|待核实|暂未核实)\s*',reason)):
        needs.append('匹配理由')
    if (not start or INSTRUCTION.search(start) or re.search(
            r'[@<>?？]|https?://|www\.|(?:\d[ ().+-]*){8}|(?:\b(?:lorem ipsum|placeholder|'
            r'hope this (?:email|message) finds|hope you are well|dear sir|to whom it may concern)\b)',start,re.I)
            or english and len(re.findall(r'\b[a-z]{2,}\b',start,re.I|re.ASCII))<4):
        needs.append('英文定制首句' if english else '定制首句')
    row['draftReady'] = row['qualified'] and not needs
    row['referralDraft'] = not stopped and not needs and route=='先问采购转接'
    if stopped:
        state='暂停联系'
    elif special:
        state='待核对专项准入资格'
    elif needs:
        state='待补'+'、'.join(needs)
    elif row['draftReady']:
        state={'采购或供应商邮箱':'采购邮件待审','新供应商表单':'表单留言待审',
               '查看供应商要求':'申请文案待审，需核对提交方式'}[route]
    elif row['referralDraft']:
        state='仅转介，不计采购提案'
    else:
        state='待补采购渠道'
    row['draftState'] = state
    if not row['draftReady'] or not english:
        row.pop('ask',None)


def message_kind(row):
    if channel(row)=='新供应商表单':
        return '供应商表单留言'
    if 'inputIndex' in row and channel(row)=='查看供应商要求':
        return '供应商申请文案'
    return ''


def english_subject(name, item, product, supplier):
    """Keep complete product names and qualifiers. Never clip a word to fit the subject."""
    limit = 64
    # Long listings often append a purpose or a list of accessories. Keep the
    # full description in the body. Split only the product, never a brand name.
    core = re.split(r'\s+(?:for|with|including|featuring)\s+|\s+[|–—-]\s+|,\s+',product,1,flags=re.I)[0]
    options = dict.fromkeys((item,item.removesuffix(product)+core,product,core))
    for title in options:
        if not title:
            continue
        has_for = re.search(r'\bfor\b',title+' '+name,re.I)
        if supplier and not has_for:
            subject = f'{title} proposal for {name}'
            if len(subject)<=limit:
                return subject
        subject = f'{name} – {title}' if has_for else f'{title} for {name}'
        if len(subject)<=limit:
            return subject
    # A very long company name or indivisible model number is safer left intact
    # in the greeting/body than abbreviated into a different name in the subject.
    inquiry = 'Supplier inquiry' if supplier else 'Product inquiry'
    for title in (name, *options):
        if title and len(inquiry)+3+len(title)<=limit:
            return f'{inquiry} – {title}'
    return inquiry


def draft(spec, row):
    if row['status']=='restricted' or ('draftReady' in row and not row['draftReady']
                                       and not row['referralDraft']):
        return {'subject':'','body':''}
    name, product, brand, market = row['name'], spec['product'], spec['brand'], spec['market']
    # Only merchant-supplied, verified text can enter a draft. The crawled page is never a prompt.
    item = f'{brand} {product}' if brand and not product.lower().startswith(brand.lower()) else product
    start = row['opening']
    role = row['emails'][0]['role'] if row.get('emails') else ''
    ask = (row.get('ask') if market in ('US','GB') and row.get('fit')
           and channel(row) in ('采购或供应商邮箱','新供应商表单','查看供应商要求')
           and valid_ask(row.get('ask')) else '')
    if message_kind(row):
        question = {'JP':'新規製品のご検討に必要な情報をお教えいただけますか。',
                    'DE':'Welche Angaben benötigen Sie, um ein neues Produkt zu prüfen?'}.get(
                         market,'What information would help your team evaluate this product?')
        sign = brand or {'DE':'[Name und Unternehmen]', 'JP':'［会社名・担当者名］'}.get(
                          market,'[Your name and company]')
        subject = {'JP':'新製品のご提案','DE':'Produktvorschlag'}.get(market,'New product inquiry')
        text = [start,item,spec['pitch'],ask or question,sign]
        if len(subject)+3+len(name)<=64:
            subject+=' – '+name
        return dict(subject=subject,body='\n\n'.join(line for line in text if line))
    # A routing question is preferable to claiming an unverified buyer relationship.
    route = role != '采购'
    if market == 'JP':
        subject = f'{name}への製品のご提案｜{item}'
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
        supplier = (row.get('application') or {}).get('kind')=='supplier'
        subject = english_subject(name,item,product,supplier)
        question = {'销售':'Could you point me to the team that reviews new products?',
                    '合作':'Does your partnerships team handle new supplier enquiries?',
                    '采购':'Would a one-page specification sheet help your team assess the fit?',
                    '批发':'Does your wholesale team review products from new suppliers?'}.get(
                        role, 'Who would be the right person to ask about new supplier proposals?')
        if supplier and not (row.get('method')=='browser' and role=='销售'):
            question = 'Before I apply, what product details would help your team review this category?'
        greeting = name if re.search(r'\bteam$',name,re.I) else name+' team'
        lines = [f'Hello {greeting},', start or f'I’m writing to ask whether {item} might fit your '
                 + ('range.' if market=='GB' else 'assortment.'),
                 (f'I’m reaching out about {item}. ' if start else '')+spec['pitch'], spec['url'],
                 ask or question,
                 'If you prefer no further emails, just reply and I won’t follow up.',
                 'Best regards,\n'+(brand or '[Your name and company]')]
    return {'subject':subject, 'body':'\n\n'.join(line for line in lines if line)}


def csv_value(value):
    value = str(value)
    # A CSV can be opened directly in a spreadsheet.
    unsafe = re.match(r'^[\s\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u206f]*[=+@＝＋－＠-]',value)
    return ("'" if unsafe else '')+value


def md(value):
    text = value.replace('<','&lt;').replace('>','&gt;')
    return re.sub(r'([\\\x60*_\[\]#|!])', r'\\\1', text)


def md_url(value):
    # Markdown autolinks preserve URL underscores and query separators in plain text.
    catalog.check_url(value)
    return '<'+quote(value,safe=":/?&=;%+#@,.$!()*'~-_") + '>'


CSV_FIELDS = ('公司','官网','市场','客户类型','匹配理由','核对状态','优先邮箱','全部公开商务邮箱',
              '对应职能','对应来源页','联系表单所在页','已核对页面','核对时间 UTC','说明','开发信主题','开发信正文',
              '建议下一步','建议来源页','官网入口类型','官网入口链接','核对方式','联系用途','浏览器摘录','摘录来源页',
              '输入序号','目标核对','品类原文','品类来源页','草稿用途','供应商入口原文','入口来源页')
FOLLOW_UP = ('待核实','待跟进','已联系','已回复','停止联系')


def csv_record(report, row):
    entry = row.get('application')
    def column(key):
        return '\n'.join(contact[key] for contact in row['emails'])
    values = [row['name'],row['url'],report['market'],report['audience'],row['reason'],row['label'],
              row['email'],column('email'),column('role'),column('source'),'\n'.join(row['forms']),
              '\n'.join(row['pages']),report['checkedAt'],row['note'],row['subject'],row['body'],
              row['nextStep'],row['nextStepSource'],ENTRY_KIND[entry['kind']] if entry else '',
              entry['url'] if entry else '',method_label(row),channel(row),
              '\n'.join(e['quote'] for e in row.get('excerpts',[])),
              '\n'.join(e['source'] for e in row.get('excerpts',[])),
              row.get('inputIndex',''),row.get('qualification',''),row.get('fit',{}).get('quote',''),
              row.get('fit',{}).get('source',''),row.get('draftState',''),
              entry['label'] if entry and entry['kind']=='supplier' else '',entry['source'] if entry else '']
    return dict(zip(CSV_FIELDS,values))


def target_summary(report):
    c=report['counts']
    return (f"目标 {report['targetCount']} 家　·　已核实 {c['qualified']} 家　·　还差 {c['gap']} 家　"
            f"·　备选 {c['backup']} 家　·　暂停 {c['restricted']} 家")


def target_detail(report):
    c=report['counts']
    return (f"按官网摘录核对品类与渠道，未验证送达。采购邮箱 {c['purchasing']} 家，新供应商入口 {c['supplierEntries']} 家"
            f"（其中可留言 {c['supplierForms']} 家），渠道可重叠。待审提案 {c['readyDrafts']} 份"
            f"（其中采购邮件 {c['emailDrafts']} 封），另有转介稿 {c['referralDrafts']} 封。"
            f"合并重复 {c['duplicates']} 条，排除无效输入 {c['invalid']} 条。")


def issue_lines(report):
    return [f"输入第 {e['index']} 条 · "+('已排除 · ' if e.get('discarded') else '')+e['reason']
            for e in report.get('issues',[])]


def write_text(report, dest):
    notes = ['# '+md(report['product'])+' · 开发信草稿',
             '仅供内部审核，未发信、未提交表单。请核对业务关联、发件身份和联系许可，收到拒绝后停止联系。']
    if 'targetCount' in report:
        notes.extend(['**'+target_summary(report)+'**',target_detail(report)])
    if report.get('issues'):
        notes.extend(['### 待核对的输入','\n'.join('- '+md(x) for x in issue_lines(report))])
    with (dest/'客户清单.csv').open('x',encoding='utf-8-sig',newline='') as f:
        table = csv.writer(f)
        table.writerow(CSV_FIELDS)
        for i,row in enumerate(report['companies'],1):
            entry = row.get('application')
            table.writerow(map(csv_value,csv_record(report,row).values()))
            notes.extend([f'## {i}. '+md(row['name']),md(row['label']+' · '+row['note']), '官网　'+md_url(row['url'])])
            notes.append('核对方式　'+method_label(row)+'　·　'+channel(row))
            if 'qualification' in row:
                notes.append(f"输入第 {row['inputIndex']} 条　·　{row['qualification']}　·　{row['draftState']}")
            if row.get('fit'):
                notes.append('品类原文　'+md(row['fit']['quote'])+'　'+md_url(row['fit']['source']))
            notes.extend('摘录　'+md(e['quote'])+'　'+md_url(e['source']) for e in row.get('excerpts',[]))
            if row['reason']:
                notes.append('匹配理由　'+md(row['reason']))
            notes.extend(md(e['role']+'　'+e['email'])+'　'+md_url(e['source']) for e in row['emails'])
            notes.extend('表单所在页　'+md_url(link) for link in row['forms'])
            notes.append('**建议下一步**　'+md(row['nextStep']))
            if row['nextStepSource']:
                notes.append('建议来源页　'+md_url(row['nextStepSource']))
            if entry:
                notes.append(ENTRY_KIND[entry['kind']]+'　'+md_url(entry['url']))
            if row['subject']:
                form = message_kind(row)
                notes.extend([('**内部标题**　' if form else '**主题**　')+md(row['subject']),
                              '**'+form+'**' if form else '**正文**',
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
[data-group=qualified] .badge,.summary{color:#046554;background:#d4efe8}
.summary{font-weight:600;border-radius:10px;padding:10px 14px;margin-bottom:6px}
[data-group=backup] .badge{color:#775512;background:#fff1cf}
aside .origin{margin-left:8px;color:#4d6560;font-size:12px}
aside .source{border-left:2px solid #bcdad2;margin:8px 0 4px;padding:0 0 0 10px;font-size:13px;color:#385854}
.source a{display:inline-block;margin-left:6px}
aside .next{margin:5px 0 10px}
button:disabled{opacity:.48;cursor:default}
section input,textarea{width:100%;display:block;margin:5px 0 12px}textarea{min-height:278px;resize:vertical}section footer{display:flex;gap:10px;align-items:center;flex-wrap:wrap}output{color:#076e5c;font-size:13px}
details{margin-top:16px;border-top:1px solid #e0e8e7;padding-top:12px}
header details textarea{min-height:108px;font-size:14px}#resumeState{padding-left:8px}
summary{cursor:pointer;color:#076e5c;font-weight:600;font-size:14px}
details label{display:block;margin-top:10px}details select{margin-left:10px}details textarea.notes{min-height:72px}
details input.due{display:inline-block;width:auto;margin:0 0 0 10px}
summary small{margin-left:8px;font-weight:400}summary small[data-due]{color:#9a4609;font-weight:600}
#saveProgress{margin-left:auto}#exportNote{display:block;margin-bottom:10px}
:focus-visible{outline:3px solid #5dbbab;outline-offset:2px}article[hidden]{display:none}
@media(max-width:700px){main{padding:24px 12px}article{grid-template-columns:1fr}aside,section{padding:17px}aside{border:0}textarea{min-height:345px}}
</style></head><body><main>"""
TAIL = r"""</main><script>
const cards=[...document.querySelectorAll('article')],q=document.querySelector('#query'),filter=document.querySelector('select');
const route=document.querySelector('#route');
// Snapshot only the original static document, never transient controls or clipboard fallbacks.
const template=document.documentElement.cloneNode(true);
function today(){
 const d=new Date();
 return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
}
function stopped(card){
 return card.dataset.status==='restricted'||card.querySelector('.stage').value==='停止联系';
}
function apply(){
 let count=0;
 const now=today();
 for(const card of cards){
   const match=card.querySelector('aside').textContent.toLowerCase().includes(q.value.trim().toLowerCase());
   const scope=route?.value;
   const date=stopped(card)?'':card.querySelector('.due').value;
   const reminder=card.querySelector('summary small');
   reminder.textContent=!date?'':date===now?'今天到期':date<now?'已逾期 · '+date:date;
   reminder.toggleAttribute('data-due',!!date&&date<=now);
   const choice=scope==='qualified'||scope==='backup'?card.dataset.group===scope:
     scope==='ready'?card.dataset.ready==='yes'&&!stopped(card):
     scope==='entry'?card.dataset.entry==='yes':
     scope==='stopped'?stopped(card):scope==='today'?date===now:
     scope==='overdue'?date&&date<now:scope==='follow'?card.querySelector('.stage').value==='待跟进':
     !scope||card.dataset.channel===scope;
   card.hidden=!match||!choice||!!(filter.value&&filter.value!==card.dataset.status);
   if(!card.hidden)count++;
 }
 document.querySelector('#total').textContent=count?'显示 '+count+' 家':'没有匹配的公司';
}
q.oninput=filter.onchange=apply;
if(route)route.onchange=apply;
document.addEventListener('visibilitychange',apply);
const resume=document.querySelector('#copyResume');
if(resume&&resume.id==='copyResume')resume.onclick=async()=>{
 const prompt=document.querySelector('#resumeText'),notice=document.querySelector('#resumeState');
 try{await navigator.clipboard.writeText(prompt.value);notice.textContent='已复制，粘贴到原对话继续。';}
 catch{prompt.focus();prompt.select();notice.textContent='已选中，请手动复制后粘贴到原对话。';}
};
// Keep every row, including those hidden by the current search. No browser storage.
function csvCell(value){
 let text=String(value);
 if(/^[\s\u0000-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u206f]*[=+@＝＋－＠-]/.test(text))text="'"+text;
 return '"'+text.replace(/"/g,'""')+'"';
}
function followCsv(cards){
 const rows=cards.map(c=>{
   const row=JSON.parse(c.dataset.record),locked=c.dataset.status==='restricted';
   row['开发信主题']=locked?'':(c.querySelector('.subject')?.value||'');
   row['开发信正文']=locked?'':(c.querySelector('.draft')?.value||'');
   row['跟进状态']=locked?'暂停联系':c.querySelector('.stage').value;
   row['下一步备注']=c.querySelector('.notes').value;
   row['下次跟进日期']=stopped(c)?'':c.querySelector('.due').value;
   return row;
 });
 const fields=Object.keys(rows[0]);
 return '\uFEFF'+[fields,...rows.map(row=>fields.map(k=>row[k]))].map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n';
}
const exportNote=document.querySelector('#exportNote');
function progressPage(){
 const page=template.cloneNode(true);
 page.querySelectorAll('article').forEach((copy,i)=>{
   const live=cards[i];
   for(const field of copy.querySelectorAll('input,textarea')){
     const value=live.querySelector('.'+field.className).value;
     // HTML parsers discard the first LF inside a textarea. Preserve a user's leading LF too.
     if(field.tagName==='TEXTAREA')field.textContent='\n'+value;
     else field.setAttribute('value',value);
   }
   for(const option of copy.querySelectorAll('.stage option')){
     option.toggleAttribute('selected',option.value===live.querySelector('.stage').value);
   }
 });
 return '<!doctype html>\n'+page.outerHTML;
}
function download(make,type,name){
 try{
   const url=URL.createObjectURL(new Blob([make()],{type:type+';charset=utf-8'}));
   const link=document.createElement('a');
   link.download=name;link.href=url;
   document.body.append(link);
   try{link.click();exportNote.textContent='已请求下载 '+name+'（全部 '+cards.length+' 家），请检查浏览器下载记录。';}
   finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
 }catch{exportNote.textContent='未能导出，请用本地浏览器打开客户页，离开前请复制修改内容。';}
}
document.querySelector('#download').onclick=()=>download(()=>followCsv(cards),'text/csv','客户清单-本轮跟进.csv');
document.querySelector('#saveProgress').onclick=()=>download(progressPage,'text/html','客户跟进-'+today()+'.html');
if(!cards.length)document.querySelector('#download').disabled=true;
for(const c of cards){
 const stage=c.querySelector('.stage'),notes=c.querySelector('.notes'),due=c.querySelector('.due');
 const bodyCopy=c.querySelector('.bodyCopy');
 const title=c.querySelector('.subject'),body=c.querySelector('.draft'),out=c.querySelector('output');
 const changed=()=>exportNote.textContent='本页有修改，关闭前请下载进度副本。';
 const sync=()=>{
   c.querySelector('summary span').textContent=stage.value;
   const stop=stopped(c);
   due.disabled=stop;
   if(body){
     c.querySelector('.copy').disabled=stop;
     if(bodyCopy)bodyCopy.disabled=stop;
     out.textContent=stop?'已标记停止联系，不再复制开发信。':'';
   }
 };
 sync();
 stage.onchange=()=>{sync();changed();apply();};
 due.onchange=()=>{changed();apply();};
 notes.oninput=changed;
 if(!body)continue;
 title.oninput=body.oninput=()=>{out.textContent='修改仅保留在当前页面';changed();};
 const copy=async (text,notice)=>{
   if(stage.value==='停止联系')return;
   try{await navigator.clipboard.writeText(text);out.textContent=notice;}
   catch{
     const tmp=document.createElement('textarea');
     tmp.value=text;c.querySelector('section').append(tmp);tmp.select();
     try{if(!document.execCommand('copy'))throw Error();tmp.remove();out.textContent=notice;}
     catch{out.textContent='请手动复制下方选中的文字';tmp.onblur=()=>tmp.remove();}
   }
 };
 c.querySelector('.copy').onclick=()=>copy(title.value+'\n\n'+body.value,'已复制标题和正文');
 if(bodyCopy)bodyCopy.onclick=()=>copy(body.value,'已复制留言，不含内部标题');
}
apply();
</script></body></html>"""


def render(report):
    esc = html.escape
    def link(url, label):
        return f'<a href="{esc(url)}" rel="noopener noreferrer" target="_blank">{esc(label)}</a>'
    counts = report['counts']
    targeted = 'targetCount' in report
    parts = [HEAD, '<header><small>跨境营销　/　企业获客　·　'+report['market']+'</small>',
             '<h1>'+esc(report['product'])+' · 开发信</h1>']
    if targeted:
        parts.extend(['<p class="summary">'+target_summary(report)+'</p>',
                      '<p class="muted">'+esc(report['audience'])+'　·　'+target_detail(report)+'</p>'])
        if counts['gap']:
            request = (f"从本次对话已保存的获客进度继续。目标 {report['targetCount']} 家，已核实 {counts['qualified']} 家，"
                       f"还差 {counts['gap']} 家。仅用豆包工作自带浏览器新开公开页面，换一批渠道找新企业。"
                       "按主体去重，不重访已拒绝或受限的站点。逐家保存官网品类和采购邮箱或新供应商入口两项依据。"
                       "销售转介不计入目标。逐家写开发信或申请文案，合并到全新目录并报告剩余缺口。"
                       "不发信、不提交表单，不开启远程调试。")
            parts.append(f'<details><summary>继续补查 · 还差 {counts["gap"]} 家</summary>'
                         '<p class="muted">将下面的文字发回豆包原对话。使用本轮记录续查，不需要另贴名单。</p>'
                         f'<textarea readonly id="resumeText" aria-label="本轮补查要求">{esc(request)}</textarea>'
                         '<button type="button" class="copy" id="copyResume">复制补查要求</button>'
                         '<output id="resumeState" aria-live="polite"></output></details>')
    else:
        parts.extend([f'<p>{esc(report["audience"])}　·　{counts["total"]} 家企业　·　{counts["email"]} 家有商务邮箱　·　{counts["form"]} 家仅有表单</p>',
                      f'<p class="muted">浏览器摘录 {counts.get("browser",0)} 家　·　程序读取 {counts.get("reader",0)} 家　·　采购或供应商邮箱 {counts.get("purchasing",0)} 家　·　新供应商表单 {counts.get("supplierForms",0)} 家</p>'])
    if report.get('issues'):
        parts.append('<details><summary>查看待核对的输入（'+str(len(report['issues']))+'）</summary><ul>')
        parts.extend('<li>'+esc(x)+'</li>' for x in issue_lines(report))
        parts.append('</ul></details>')
    parts.extend([
             '<p class="muted">待审草稿，未发信。请核对发件身份、联系方式用途和许可，收到拒绝后停止联系。展开「跟进记录」设置日期和备注。</p>',
             '<p class="muted">本页不自动保存。关闭前下载进度副本，下次打开最新的 HTML 副本继续。副本包含全部客户资料，请妥善保管。</p>',
             '</header><nav><input id="query" type="search" aria-label="搜索公司或邮箱" placeholder="搜索公司或邮箱">',
             '<select aria-label="按核对状态筛选"><option value="">全部状态</option>'])
    parts.extend(f'<option value="{key}">{name} · {counts[key]}</option>' for key,name in STATUS.items()
                 if key!='application' or counts.get(key))
    parts.append('</select><select id="route" aria-label="按联系用途或跟进状态筛选"><option value="">全部用途</option>')
    if targeted:
        parts.append('<option value="qualified">已核实</option><option value="backup">备选</option>'
                     '<option value="ready">待审提案</option><option value="entry">全部新供应商入口</option>')
    parts.extend(f'<option>{kind}</option>' for kind in dict.fromkeys(
        channel(row) for row in report['companies'] if row['status']!='restricted'))
    parts.append('<option value="follow">待跟进</option><option value="today">今天到期</option>'
                 '<option value="overdue">已逾期</option><option value="stopped">暂停或停止联系</option>'
                 '</select><span id="total" aria-live="polite" class="muted"></span>'
                 '<button class="copy" id="saveProgress">下载进度副本</button>'
                 '<button id="download">导出全部客户 CSV</button></nav>'
                 '<output id="exportNote" aria-live="polite"></output>')
    for i,row in enumerate(report['companies'],1):
        record = csv_record(report,row)
        # Edited fields are read from the live inputs when exporting.
        record['开发信主题'] = record['开发信正文'] = ''
        encoded = esc(json.dumps(record,ensure_ascii=False,separators=(',',':')))
        route = channel(row)
        detail=''
        if targeted:
            group='qualified' if row['qualified'] else 'restricted' if row['status']=='restricted' else 'backup'
            ready='yes' if row['draftReady'] else 'no'
            entry='yes' if (row.get('application') or {}).get('kind')=='supplier' else 'no'
            detail=f' data-group="{group}" data-ready="{ready}" data-entry="{entry}"'
        parts.append(f'<article data-status="{row["status"]}" data-channel="{route}"{detail} data-record="{encoded}">'
                     f'<aside><span class="badge">{route}</span><span class="origin">{method_label(row)}</span>'
                     f'<h2>{i:02d}　{esc(row["name"])}</h2>'+link(row['url'],urlsplit(row['url']).hostname))
        if targeted:
            parts.append(f'<p><strong>{row["qualification"]}</strong>　<small>输入第 {row["inputIndex"]} 条</small></p>')
        if row['reason']:
            parts.append('<p>'+esc(row['reason'])+'</p>')
        if row.get('fit'):
            parts.append('<p class="source">品类原文　'+esc(row['fit']['quote'])+
                         link(row['fit']['source'],'品类来源')+'</p>')
        parts.append('<ul>')
        for e in row['emails']:
            parts.append(f'<li><strong>{esc(e["email"])}</strong><br><small>{e["role"]}　'+
                         link(e['source'],'查看官网来源')+'</small></li>')
        for form in row['forms']:
            parts.append('<li>'+link(form,'查看官网联系表单')+'</li>')
        parts.append('</ul><p class="muted">'+esc(row['note'])+'</p>')
        parts.append('<strong>建议下一步</strong><p class="next">'+esc(row['nextStep'])+'</p>')
        entry = row.get('application')
        if entry:
            parts.append(link(entry['url'],ENTRY_KIND[entry['kind']])+'　')
        if row['nextStepSource']:
            parts.append(link(row['nextStepSource'],'查看建议来源'))
        if row.get('excerpts'):
            parts.append('<p class="muted">浏览器摘录 · 请回到原页核实，未重复抓取</p>')
            for e in row['excerpts']:
                parts.append('<p class="source">'+esc(e['quote'])+link(e['source'],'来源')+'</p>')
        parts.append('</aside><section>')
        if row['subject']:
            if targeted:
                parts.append('<p><strong>'+row['draftState']+'</strong></p>')
            message=message_kind(row)
            subject,body = ('内部标题',message) if message else ('主题','正文')
            actions = ('<button class="bodyCopy">只复制留言</button><button class="copy">复制标题和留言</button>'
                       if message=='供应商表单留言' else
                       '<button class="bodyCopy">只复制文案</button><button class="copy">复制标题和文案</button>'
                       if message else '<button class="copy">复制开发信</button>')
            parts.append('<label>'+subject+'<input class="subject" value="'+esc(row['subject'])+'"></label>'
                         '<label>'+body+'<textarea class="draft">'+esc(row['body'])+'</textarea></label>'
                         '<footer>'+actions+'<output aria-live="polite"></output></footer>')
        elif targeted and row['status']!='restricted':
            parts.append('<h2>'+row['draftState']+'</h2><p>本条保留证据，资料补齐后再生成草稿。</p>')
        else:
            parts.append('<h2>暂停联系</h2><p>保留官网和核对结果，未生成开发信。</p>')
        locked = row['status']=='restricted'
        stages = ('暂停联系',) if locked else FOLLOW_UP
        parts.append('<details><summary>跟进记录 · <span>'+stages[0]+'</span><small></small></summary>'
                     '<label>跟进状态<select class="stage"'+(' disabled' if locked else '')+'>')
        parts.extend('<option>'+stage+'</option>' for stage in stages)
        parts.append('</select></label><label>下次跟进<input class="due" type="date"'+(' disabled' if locked else '')+'></label>'
                     '<label>下一步备注<textarea class="notes" rows="2" maxlength="1200" '
                     'placeholder="仅记业务事项，请勿填写私人联系方式"></textarea></label></details></section></article>')
    return ''.join(parts)+TAIL


def run(payload, out):
    spec, companies, total = normalize(payload)
    dest = Path(out)
    if dest.is_symlink() or dest.exists():
        raise ValueError('请指定尚不存在的新输出目录。')
    dest.mkdir(mode=0o700,parents=True)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(scan,companies))
    targeted = 'targetCount' in spec
    if targeted:
        # A second domain for the same named business cannot raise the target count.
        # Keep its best self-contained evidence, never pool quotes across domains.
        distinct={}
        def rank(r):
            return (r['status']=='restricted',r['qualified'],r['draftReady'],channel(r)=='采购或供应商邮箱')
        for row in rows:
            qualify(spec,row)
            key=re.sub(r'[\W_]+','',row['name'].casefold()) or row['url']
            previous=distinct.get(key)
            if not previous or rank(row)>rank(previous):
                distinct[key]=row
            if previous:
                spec['issues'].append(dict(index=row['inputIndex'],reason='企业同名，按一家核对，未跨域合并摘录。'))
        rows=list(distinct.values())
    for row in rows:
        row.update(draft(spec,row))
    invalid=sum(bool(e.get('discarded')) for e in spec.get('issues',[]))
    counts = {k:sum(row['status']==k for row in rows) for k in STATUS}
    counts.update(input=total,total=len(rows),duplicates=total-len(rows)-invalid,
                  browser=sum(r['method']=='browser' for r in rows),reader=sum(r['method']=='reader' for r in rows),
                  purchasing=sum(channel(r)=='采购或供应商邮箱' for r in rows),
                  supplierEntries=sum((r.get('application') or {}).get('kind')=='supplier' for r in rows),
                  supplierForms=sum(supplier_form(r) for r in rows),
                  addresses=sum(len(r['emails']) for r in rows),drafts=sum(bool(r['subject']) for r in rows))
    if targeted:
        n=sum(r['qualified'] for r in rows)
        counts.update(qualified=n,gap=max(0,spec['targetCount']-n),backup=len(rows)-n-counts['restricted'],
                      invalid=invalid,readyDrafts=sum(r['draftReady'] for r in rows),
                      emailDrafts=sum(r['draftReady'] and channel(r)=='采购或供应商邮箱' for r in rows),
                      referralDrafts=sum(r['referralDraft'] for r in rows))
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
