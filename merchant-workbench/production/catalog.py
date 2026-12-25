#!/usr/bin/env python3
"""Offline review copies of a public product gallery. Standard library only."""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import struct
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit, urlunsplit

MIB = 1024 * 1024
PAGE_LIMIT, IMAGE_LIMIT, TOTAL_LIMIT = 4 * MIB, 8 * MIB, 48 * MIB
MAX_IMAGES, MAX_ATTEMPTS = 12, 16
REVIEW = '仅供本机内部审片。未获得商用授权，发布或投放前须另行核实图片、品牌和肖像授权。'
MIMES = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp'}
SECRET = re.compile(r'(?:token|auth|passw|secret|cookie|session|signature|credential|api.?key|'
                    r'(?:^|[_-])(?:sig|key|jwt|access|password|code)(?:$|[_-]))', re.I)
NOT_IMAGE = re.compile(r'\.(?:mp[34]|m4[av]|mov|ogg|aac|wav|flac|webm|avi|gif|svg|m3u8|pdf)(?:/|$)', re.I)
DIRECT_IMAGE = re.compile(r'\.(?:jpe?g|webp|png)$', re.I)
SHOPIFY = 'cdn.shopify.com'


def check_url(url, hosts=None):
    if not isinstance(url, str) or len(url) > 2048 or re.search(r'[\s\\\x00-\x1f\x7f]', url):
        raise ValueError('需要公开 HTTPS 商品地址。')
    p = urlsplit(url)
    host = p.hostname or ''
    if (p.scheme != 'https' or not re.fullmatch(
            r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host)
            or p.netloc.lower() not in (host, host + ':443') or p.fragment
            or re.search(r'\.(?:localhost|internal|local|home|onion|lan)$', host)
            or (hosts is not None and host not in hosts)):
        raise ValueError('仅接受同品牌公开 HTTPS 地址，不接受登录信息、IP 或其他端口。')
    if (any(SECRET.search(k) for k in parse_qs(p.query, keep_blank_values=True, max_num_fields=50))
            or re.search(r'(?:^|[?&;])(?:token|key|password|auth|session|signature)=', unquote(p.query), re.I)
            or re.search(r'(?i)(?:^|[/;])(?:login|account|sign-in|oauth|private|checkout|cart|admin)(?:/|$)',
                         unquote(p.path))
            or re.search(r'[\x00-\x1f\\\x7f]', unquote(url))):
        raise ValueError('链接可能含凭证或非公开内容。请改用公开商品链接。')
    return p


def brand_hosts(host):
    base = host.removeprefix('www.')
    if host == SHOPIFY:
        return {SHOPIFY}
    return {host, base, 'www.' + base, *[prefix + '.' + base for prefix in
                                        ('images', 'img', 'cdn', 'media', 'static')]}


def image_store(p):
    """The shared Shopify CDN only serves as a source for one merchant's static gallery."""
    path = unquote(p.path)
    if (EXCLUDE.search(path) or NOT_IMAGE.search(path)
            or re.search(r'(?:^|/)\.{1,2}(?:/|$)|%(?:2e|2f|5c)', path, re.I)):
        raise ValueError('跳过非商品图片。')
    if p.hostname == SHOPIFY:
        match = re.fullmatch(r'(/s/files/(?:[0-9]+/){2,6})(?:products|files)/[^/]+', path)
        if not match or not DIRECT_IMAGE.search(path):
            raise ValueError('仅支持 Shopify 公开商品图片。')
        return match[1]
    return ''


def public_ip(ip):
    address = ipaddress.ip_address(ip)
    if not address.is_global or address.is_multicast or address.is_reserved:
        return False
    if address.version == 6:
        return (address in ipaddress.ip_network('2000::/3') and not
                (address.is_site_local or address.ipv4_mapped or address.sixtofour or address.teredo))
    return address not in ipaddress.ip_network('192.0.0.0/24')


class PublicConnection(http.client.HTTPSConnection):
    """Resolve once. The TLS socket uses that exact public IP and the original host for SNI."""
    def connect(self):
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        if not addresses or not all(public_ip(row[4][0]) for row in addresses):
            raise ValueError('拒绝本地或非公开地址。')
        family, kind, proto, _, endpoint = sorted(addresses, key=lambda row: row[0] != socket.AF_INET)[0]
        with socket.socket(family, kind, proto) as raw:
            raw.settimeout(self.timeout)
            raw.connect(endpoint)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def read_limited(response, limit, deadline):
    length = response.getheader('Content-Length')
    if (length is not None and (not length.isdigit() or int(length) > limit)
            or response.getheader('Content-Encoding', 'identity').lower() != 'identity'):
        raise ValueError('文件超出大小限制或使用了不支持的压缩。')
    body = bytearray()
    while len(body) <= limit:
        if time.monotonic() > deadline:
            raise TimeoutError('公开资源响应超时。')
        chunk = response.read1(min(65536, limit + 1 - len(body)))
        if not chunk:
            break
        body.extend(chunk)
    if len(body) > limit or (length and len(body) != int(length)):
        raise ValueError('文件不完整或超过大小限制。')
    return bytes(body)


class RequestError(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__('来源未提供公开资源（HTTP %s）。' % status)


def fetch(url, hosts, image=False, limit=PAGE_LIMIT):
    accepts = ', '.join(MIMES) if image else 'text/html, application/xhtml+xml'
    # No proxy, cookies, netrc, Authorization headers, client certificates or JS.
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_default_certs()
    deadline = time.monotonic() + 32
    store = image_store(check_url(url, hosts)) if image else ''
    for _ in range(4):
        p = check_url(url, hosts)
        if NOT_IMAGE.search(unquote(p.path)) or (image and image_store(p) != store):
            raise ValueError('跳过非商品图片。')
        path = quote(p.path or '/', safe="/!$&'()*+,;=:@-._~%")
        query = quote(p.query, safe="/?:@!$&'()*+,;=-._~%")
        connection = PublicConnection(p.hostname, timeout=12, context=tls)
        try:
            connection.request('GET', urlunsplit(('', '', path, query, '')), headers={
                'Accept': accepts, 'Accept-Encoding': 'identity', 'User-Agent': 'MerchantCatalog/1.0',
                'Connection': 'close',
            })
            with connection.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader('Location')
                    if not location:
                        raise ValueError('缺少跳转地址。')
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise RequestError(response.status)
                mime = response.headers.get_content_type()
                if mime not in (MIMES if image else ('text/html', 'application/xhtml+xml')):
                    raise ValueError('资源类型不符合预期。')
                return url, read_limited(response, limit, deadline), mime
        finally:
            connection.close()
    raise ValueError('跳转次数超过限制。')


def read_public(url, hosts, start, image=False, limit=PAGE_LIMIT):
    """Retry one interrupted GET. An HTTP response, refusal or validation error is final."""
    try:
        return fetch(url, hosts, image, limit)
    except (TimeoutError, ConnectionResetError, http.client.IncompleteRead):
        if time.monotonic() - start >= 115:
            raise
        time.sleep(0.5)
        return fetch(url, hosts, image, limit)


def dimensions(data, mime):
    if mime == 'image/png' and data.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'):
        if data.endswith(b'IEND\xaeB\x60\x82') and b'acTL' not in data[:128]:
            return struct.unpack_from('>II', data, 16)
    if mime == 'image/jpeg' and data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9'):
        pos = 2
        while pos + 9 < len(data) and data[pos] == 255:
            marker = data[pos + 1]
            size = int.from_bytes(data[pos + 2:pos + 4], 'big')
            if size < 2:
                break
            if marker in (192, 193, 194) and size >= 8:
                h, w = struct.unpack_from('>HH', data, pos + 5)
                return w, h
            pos += 2 + size
    if (mime == 'image/webp' and len(data) >= 30 and data[:4] == b'RIFF'
            and data[8:12] == b'WEBP' and int.from_bytes(data[4:8], 'little') == len(data) - 8):
        chunk = data[12:16]
        if chunk == b'VP8X' and not data[20] & 2:
            return tuple(1 + int.from_bytes(data[i:i+3], 'little') for i in (24, 27))
        if chunk == b'VP8L' and data[20] == 47:
            bits = int.from_bytes(data[21:25], 'little')
            return (bits & 16383) + 1, ((bits >> 14) & 16383) + 1
        if chunk == b'VP8 ' and data[23:26] == b'\x9d\x01\x2a':
            return tuple(value & 16383 for value in struct.unpack_from('<HH', data, 26))
    raise ValueError('未识别为支持的静态图片。')


def clean(text):
    return ' '.join(text.split())[:220] if isinstance(text, str) else ''


def many(value):
    return value if isinstance(value, list) else ([] if value is None else [value])


def records(value):
    return [obj for obj in many(value) if isinstance(obj, dict)]


def media_rows(value):
    """Read image records, never the poster frame of a video or 3D object."""
    for obj in many(value):
        if isinstance(obj, str):
            obj = {'src': obj}
        if (not isinstance(obj, dict) or obj.get('media_type', 'image') != 'image'
                or obj.get('@type') in ('VideoObject', 'AudioObject', '3DModel')):
            continue
        src = obj.get('contentUrl') or obj.get('src') or obj.get('url')
        if isinstance(src, str) and src.strip():
            yield src.strip(), clean(obj.get('alt') or obj.get('caption') or obj.get('name'))


EXCLUDE = re.compile(r'logo|recommend|related|cross.sell|upsell|also.like|recently|suggest|thumbnail|'
                     r'product.card|review|newsletter|footer|favicon|payment|swatch|banner|sprite|icon|'
                     r'placeholder|tracking|avatar|badge|1x1\.|猜你喜欢|推荐|相似商品', re.I)
GALLERY = re.compile(r'gallery|product[_. -]*(?:image|media|photo|slider)|pdp[_. -]*(?:main)?image', re.I)
FEATURE = re.compile(r'(?:product|pdp)[_. -]*(?:feature|detail)|feature[_. -]*(?:card|image)', re.I)
VOID = set('img source br hr meta link input area base col embed param track wbr'.split())


class ProductPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.items, self.images, self.features = [], [], [], []
        self.store_routes = []
        self.products, self.og, self.attributes = [], [], {}
        self.meta, self.heading, self.schema = {}, '', None

    def handle_starttag(self, tag, attrs):
        a = {k: v or '' for k, v in attrs}
        label = ' '.join([tag, a.get('class', ''), a.get('id', '')])[:350]
        if tag == 'meta':
            key, value = a.get('property', a.get('name', '')).lower(), a.get('content', '')
            self.meta.setdefault(key, value)
            if value and key in ('og:image', 'og:image:url') and len(self.og) < 50:
                self.og.append((value, ''))
            elif key == 'og:image:secure_url' and value.startswith('https://'):
                if self.og:
                    self.og[-1] = (value, self.og[-1][1])
                else:
                    self.og.append((value, ''))
            elif key == 'og:image:alt' and self.og:
                self.og[-1] = (self.og[-1][0], clean(value))
        if tag == 'script' and a.get('type', '').split(';')[0].strip().lower() in (
                'application/ld+json', 'application/json'):
            self.schema = ''
        if tag == 'img' and len(self.images) + len(self.features) < 150:
            context = ' '.join(v for _, v in self.stack[-12:]) + ' ' + label
            alt = clean(a.get('alt'))
            if (EXCLUDE.search(context) or EXCLUDE.search(re.sub(r'\blogo\b', '', alt, flags=re.I))
                    or re.fullmatch(r'(?:\S+\s+){0,2}logo', alt, re.I)
                    or re.search(r'\b(?:nav|header|aside|footer|promotion|accessories)\b', context, re.I)):
                return
            details = FEATURE.search(context)
            if details or GALLERY.search(context + ' ' + alt) or a.get('itemprop') == 'image':
                src = a.get('data-zoom-image') or a.get('data-src') or a.get('data-lazy-src') or a.get('src')
                if src:
                    (self.features if details else self.images).append((src, alt))
        if tag not in VOID:
            if len(self.stack) > 256:
                raise ValueError('商品页嵌套过深。')
            self.stack.append((tag, label))

    def handle_endtag(self, tag):
        if tag == 'script' and self.schema is not None:
            try:
                payload = json.loads(self.schema)
                for obj in records(payload):
                    for item in [obj] + records(obj.get('@graph')) + records(obj.get('mainEntity')):
                        kinds = many(item.get('@type'))
                        if 'Product' in kinds or 'ProductGroup' in kinds:
                            self.items.append(item)
                    for item in [obj] + records(obj.get('product')):
                        if (clean(item.get('title')) and isinstance(item.get('variants'), list)
                                and (item.get('images') or item.get('media') or item.get('featured_image'))):
                            self.products.append(item)
            except (ValueError, RecursionError):
                pass
            self.schema = None
        for i in range(len(self.stack) - 1, max(-1, len(self.stack) - 25), -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, text):
        if self.schema is not None:
            self.schema += text
        elif self.stack and self.stack[-1][0] == 'script':
            # Some server-rendered stores embed the selected child gallery in
            # the public product page. Parse the JSON literal only, never JS.
            start = re.match(r'\s*window\.__remixContext\s*=\s*(?=\{)', text)
            if start:
                try:
                    state, end = json.JSONDecoder().raw_decode(text, start.end())
                    suffix = text[end:].lstrip()
                    if not suffix or suffix.startswith(';'):
                        loaders = state['state']['loaderData']
                        if isinstance(loaders, dict):
                            self.store_routes.extend(route for route in loaders.values()
                                                     if isinstance(route, dict) and 'selectedVariant' in route)
                except (ValueError, TypeError, KeyError, RecursionError):
                    pass
        elif any(t == 'h1' for t, _ in self.stack[-4:]) and len(self.heading) < 220:
            self.heading += text


def category(name):
    if re.search(r'\b(?:back\s?packs?|daypacks?|rucksacks?|bags?)\b|背包|书包|双肩包|旅行包|通勤包|包袋|^包$|リュック|バックパック', name, re.I):
        return 'backpack'
    if re.search(r'headphones?|headsets?|earbuds?|earphones?|耳机|ヘッドホン|kopfhörer', name, re.I):
        return 'headphones'
    if re.search(r'\b(?:jacket|coat|fleece|sweater|hoodie|dress|shirt|jeans|pants|pullover|blazer)\b|外套|夹克|衬衫|上衣|连衣裙', name, re.I):
        return 'garment'
    return 'other'


def selected_product(entries, url, heading):
    """Prefer the canonical product; never choose the first card in a collection."""
    current = urlsplit(url)
    path = unquote(current.path).rstrip('/')
    matched = []
    wanted = selectors(url)
    for item in entries:
        title = clean(item.get('name') or item.get('title'))
        dest = clean(item.get('url') or item.get('@id'))
        handle = clean(item.get('handle'))
        if handle and path.rsplit('/', 1)[-1] != handle:
            continue
        same = False
        if dest and not dest.startswith('#'):
            link = urlsplit(urljoin(url, dest))
            resource = unquote(link.path).rstrip('/')
            same = (link.hostname in brand_hosts(current.hostname)
                    and (resource == path or (resource.startswith('/products/') and path.endswith(resource))))
            if not same:
                continue
        score = 2 * bool(same or handle) + int(bool(title) and title.casefold() == heading.casefold())
        if wanted and matches_variant(item, item, wanted):
            score += 4
        matched.append((score, item))
    if not matched:
        return {}
    score = max(n for n, _ in matched)
    hits = [item for n, item in matched if n == score]
    if len(hits) == 1 and (score or len(entries) == 1):
        return hits[0]
    return {}


def selectors(url):
    parts = urlsplit(url)
    values = {}
    # Product metadata may use fragments internally. Never send a fragment on the wire.
    for raw in (parts.query, parts.fragment):
        for key, options in parse_qs(raw, keep_blank_values=True, max_num_fields=50).items():
            key = key.casefold()
            if key in ('colour', 'color', 'attr') or key.endswith(('_color', '_colour')):
                key = 'color'
            elif key.endswith('_size'):
                key = 'size'
            elif key == 'variant_id':
                key = 'variant'
            elif key not in ('variant', 'sku', 'size'):
                continue
            if len(options) != 1 or not options[0].strip() or key in values:
                raise ValueError('商品链接包含重复或不明确的款式，请重新选择。')
            values[key] = options[0].strip().casefold()
    return values


def scalar(value):
    if isinstance(value, dict):
        value = value.get('name') or value.get('value')
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return clean(value)


def attribute(item, product, keys):
    for key in keys:
        val = scalar(item.get(key))
        if val:
            return val
    for prop in records(item.get('additionalProperty')):
        if clean(prop.get('name')).casefold() in keys:
            return scalar(prop.get('value'))
    if item is product:
        return ''
    for index, option in enumerate(many(product.get('options'))[:3]):
        key = clean(option.get('name') if isinstance(option, dict) else option)
        if key.casefold() in keys:
            choices = many(item.get('options'))
            return scalar(item.get('option' + str(index + 1)) or
                          (choices[index] if index < len(choices) else ''))
    return ''


def color_of(item, product):
    return attribute(item, product, ('color', 'colour', '颜色', '色', 'farbe', 'couleur', 'カラー'))


def size_of(item, product):
    return attribute(item, product, ('size', '尺码', '尺寸', 'größe', 'taille', 'サイズ'))


def matches_variant(item, product, wanted):
    found = selectors(clean(item.get('url') or item.get('@id')))
    ids = {
        'color': color_of(item, product),
        'size': size_of(item, product),
        'variant': str(item.get('id') or ''),
        'sku': scalar(item.get('sku')),
    }
    return all(val in (found.get(key), ids[key].casefold()) for key, val in wanted.items())


def identity(src, url):
    p = urlsplit(urljoin(url, src))
    args = parse_qs(p.query, keep_blank_values=True, max_num_fields=50)
    # Width changes don't change a product. IDs in query strings often do.
    for key in ('width', 'height', 'w', 'h'):
        args.pop(key, None)
    return p.hostname, unquote(p.path), tuple(sorted((k, tuple(v)) for k, v in args.items()))


def variant_rows(item, product):
    result = list(media_rows(item.get('featured_image') or item.get('image') or item.get('images')))
    for image in records(product.get('images')) + records(product.get('media')):
        linked = {str(i) for i in many(image.get('variant_ids'))}
        if ((item.get('id') and str(item['id']) in linked) or
                (item.get('image_id') and str(item['image_id']) == str(image.get('id')))):
            result.extend(media_rows(image))
    return result


SIZE_WORD = r'(?:X{0,3}[SL]|M|\d{1,3}(?:\.\d+)?(?:L|CM|MM|IN|ML|OZ))'
OPTIONAL = re.compile(r'\b(?:optional|accessories|accessory|sold separately|kit|add[ -]?on|'
                      r'not included|extra attachment|bundle|upgrade pack)\b|另售|选配|套件|另购', re.I)
ATTACHED = re.compile(r'\bwith [^,.]{2,80}\b(?:attached|installed|fitted|added)\b', re.I)


def size_suffix(name):
    found = re.search(r'(?:^|\s)(' + SIZE_WORD + r')$', name)
    return found[1] if found else ''


def same_item(name, size, alt, variant_colors=(), color=''):
    """Reject accessory demonstrations and incompatible model labels, even in the main carousel."""
    if not alt:
        return True
    if (OPTIONAL.search(alt) or ATTACHED.search(alt)) and not OPTIONAL.search(name):
        return False
    suffix = size_suffix(name)
    if size or suffix:
        base = name[:-len(suffix)].strip() if suffix else name
        expected = (size or suffix).casefold()
        # Match the model name, not an unrelated number elsewhere in the description.
        mentions = re.findall(r'(?i:\b' + re.escape(base) + r')\s+(' + SIZE_WORD + r')\b', alt)
        if any(s.casefold() not in (expected, suffix.casefold()) for s in mentions):
            return False
        if re.search(r'\b' + SIZE_WORD + r'\s*(?:/|&|and|or)\s*' + SIZE_WORD + r'\b', alt):
            return False
    if color:
        for other in variant_colors:
            if (other and other.casefold() not in color.casefold()
                    and re.search(r'(?<!\w)' + re.escape(other) + r'(?!\w)', alt, re.I)):
                return False
    return True


def check_store_options(route, url):
    """Custom Shopify option names, such as 'Tripod Type', may be lost in redirects."""
    selected = route.get('selectedVariant')
    if not isinstance(selected, dict):
        return
    options = {clean(o.get('name')).casefold(): clean(o.get('value')).casefold()
               for o in records(selected.get('selectedOptions')) if clean(o.get('name'))}
    seen = set()
    for key, values in parse_qs(urlsplit(url).query, keep_blank_values=True, max_num_fields=50).items():
        key = key.casefold()
        if key in options:
            if (key in seen or not options[key] or len(values) != 1
                    or values[0].strip().casefold() != options[key]):
                raise ValueError('商品页未确认链接中的选项，请核对款式。')
            seen.add(key)


def selected_store_gallery(routes, url, markup, hero, requested_url=None):
    """Expand a single JSON-LD image only with its verified one-variant gallery."""
    handle = unquote(urlsplit(url).path).rstrip('/').rsplit('/', 1)[-1]
    matches = [r for r in routes if r.get('handle') == handle]
    sku = clean(markup.get('sku'))
    if not handle or not sku or len(matches) != 1:
        return []
    route = matches[0]
    check_store_options(route, requested_url or url)
    if requested_url and requested_url != url:
        check_store_options(route, url)
    try:
        root, current = route['rootProduct'], route['selectedVariant']
        if (root['handle'] != handle or clean(root['title']) != clean(markup.get('name'))
                or current['sku'] != sku or not current['id'] or not current['product']['id']):
            return []
        anchor = urljoin(url, hero)
        store = image_store(check_url(anchor, {SHOPIFY}))
        if not store or current['image']['url'] != anchor:
            return []
        children = root['childProducts']['references']['nodes']
        choices = [p for p in children if p['id'] == current['product']['id']]
        if len(choices) != 1:
            return []
        child = choices[0]
        variants = child['variants']
        # A child with several SKUs can contain photos of other choices.
        if len(variants['nodes']) != 1 or variants.get('pageInfo', {}).get('hasNextPage'):
            return []
        selected = variants['nodes'][0]
        if (selected['id'] != current['id'] or selected['sku'] != sku
                or selected.get('image') and selected['image'].get('url') != anchor):
            return []
        media = child['media']['nodes']
        if not isinstance(media, list) or len(media) > 500:
            return []
    except (KeyError, TypeError, ValueError, AttributeError):
        return []
    rows = {}
    for item in records(media):
        image = item.get('image')
        if item.get('mediaContentType') != 'IMAGE' or not isinstance(image, dict):
            continue
        src = image.get('url')
        try:
            if image_store(check_url(src, {SHOPIFY})) != store:
                continue
        except ValueError:
            continue
        alt = clean(image.get('altText') or item.get('alt'))
        if not EXCLUDE.search(alt):
            rows.setdefault(src, alt)
    if anchor not in rows:
        return []
    return [(anchor, rows.pop(anchor)), *rows.items()]


def gallery(page, url, *, requested_url=None):
    heading = clean(page.heading)
    markup = selected_product(page.items, url, heading)
    shop = selected_product(page.products, url, heading)
    if shop and not shop.get('handle') and not shop.get('url'):
        title = clean(shop.get('title')).casefold()
        if (heading or markup) and title not in (heading.casefold(), clean(markup.get('name')).casefold()):
            shop = {}
    wanted = selectors(url)
    product = shop or markup
    if not product and (page.items or page.products):
        raise ValueError('无法确认当前商品。请打开单一商品页或提供品牌原图。')
    name = clean(product.get('name') or product.get('title')) or heading or clean(page.meta.get('og:title'))
    color = color_of(product, product) or clean(page.meta.get('product:color'))
    variants = records(product.get('variants') or product.get('hasVariant'))
    if len(variants) > 250 or len(many(product.get('images'))) + len(many(product.get('media'))) > 500:
        raise ValueError('商品选项太多，请提供所选款式的原图。')
    selected = {}
    groups = list(media_rows(product.get('images') or product.get('image') or product.get('media')))
    primary = list(media_rows(product.get('featured_image')))
    rows = primary + groups
    child_gallery = bool(page.store_routes and not shop and not variants and len(rows) == 1)
    if child_gallery:
        # Even on a partial response do not mix generic feature cards into a variant gallery.
        rows = selected_store_gallery(page.store_routes, url, markup, rows[0][0], requested_url) or rows
    if not rows and not variants:
        if (page.meta.get('og:type', '').lower().startswith('product')
                or page.meta.get('product:price:amount')):
            rows = page.og
        rows = rows or page.images
    if wanted and variants:
        hits = [v for v in variants if matches_variant(v, product, wanted)]
        if len(hits) != 1:
            raise ValueError('无法唯一确认链接选中的商品款式，请提供该款原图。')
        selected = hits[0]
    elif wanted and product:
        # A lone Product with its own color or a single matching listing is also verifiable.
        if not (matches_variant(product, product, wanted)
                or (len(records(product.get('offers'))) == 1 and
                    matches_variant(records(product['offers'])[0], product, wanted))):
            raise ValueError('页面未确认所选款式，请提供对应的商品图。')
    elif wanted and page.og:
        if not matches_variant({'url': page.meta.get('og:url'), 'color': color}, {}, wanted):
            raise ValueError('商品分享卡未确认所选款式，请提供对应的商品图。')
    elif wanted:
        raise ValueError('未能核实链接中的款式，请提供对应的商品图。')
    elif len(variants) == 1:
        selected = variants[0]
    elif variants:
        front = primary or page.og or rows
        hits = [v for v in variants if front and
                any(identity(src, url) == identity(front[0][0], url)
                    for src, _ in variant_rows(v, product))]
        if len(hits) != 1:
            raise ValueError('多款商品缺少明确的默认主图，请选定款式后再复制链接。')
        selected = hits[0]
    if selected:
        chosen = variant_rows(selected, product)
        color = color_of(selected, product) or color
        if len(variants) > 1:
            # Multiple colorways: never append another variant's image or a generic carousel.
            if not chosen:
                raise ValueError('缺少本款图片，请提供该款品牌原图。')
            rows = chosen
            if not shop and page.images and identity(page.images[0][0], url) == identity(chosen[0][0], url):
                others = {identity(src, url) for v in variants if v is not selected
                          for src, _ in variant_rows(v, product)}
                for src, alt in page.images:
                    if identity(src, url) in others:
                        break
                    rows.append((src, alt))
        else:
            rows = chosen + rows
    if not name or not rows:
        raise ValueError('没有识别到公开商品图库。请直接提供商品图或可公开访问的商品详情页。')
    size = size_of(selected, product) or size_of(product, product) or clean(page.meta.get('product:size'))
    item_no = scalar(selected.get('sku')) or scalar(product.get('sku'))
    dimensions_text = next((scalar(prop.get('value')) for prop in records(product.get('additionalProperty'))
                            if re.match(r'^(?:dimensions|product dimensions|尺寸规格)\b',
                                        clean(prop.get('name')), re.I)), '')
    page.attributes = {k: v for k, v in {'size': size or size_suffix(name), 'item_no': item_no,
                                        'dimensions': dimensions_text}.items() if v}
    other_colors = {color_of(v, product) for v in variants if v is not selected}
    # Structured data often points to the original, while the gallery holds a
    # resized copy with descriptive alt. Reuse its label, never its guessed URL.
    labels = {}
    for src, alt in page.images + groups:
        if alt:
            host, path, args = identity(src, url)
            labels.setdefault((host, path.rsplit('/', 1)[-1], args), set()).add(alt)
    words = set(re.findall(r'\w+', (heading or name).casefold()))
    if not child_gallery and product and len(words) >= 2 and len(variants) <= 1:
        rows = rows + [(src, alt) for src, alt in page.features
                       if words.issubset(re.findall(r'\w+', alt.casefold()))]
    unique = {}
    for src, alt in rows:
        host, path, args = identity(src, url)
        hints = labels.get((host, path.rsplit('/', 1)[-1], args), set())
        label = alt or (next(iter(hints)) if len(hints) == 1 else '')
        if not same_item(name, size, label, other_colors, color):
            continue
        unique.setdefault(urljoin(url, src), (src, label))
    if not unique:
        raise ValueError('图片仅展示其他款式或选配件，请提供当前商品的独立原图。')
    return name, color, list(unique.values())


IN_USE = re.compile(r'\b(?:attached (?:[^,.]{1,48} )?to|mounted on|installed on|on the back of|'
                    r'on a (?:model|white|grey|black) (?:car|bike)|tilted away from)\b', re.I)


def role(url, alt, page_url=''):
    text = unquote(urlsplit(url).path.rsplit('/', 1)[-1]).replace('_', ' ') + ' ' + alt
    if re.search(r'\b(?:taking photos|to take photos|carrying (?:a|the)|setup (?:at|in) the|'
                 r'on (?:the |a )?[\w -]{0,36}(?:backpack|sling bag))\b', alt, re.I):
        return 'scene'
    if re.search(r'\b(?:hanging from|in low mode|ball head|grabbing the tripod feet)\b', alt, re.I):
        return 'detail'
    if re.search(r'\b(?:people|street|commuters|lifestyle|outdoors|escalator|forest|parked|'
                 r'kneeling|crouching|sitting|walking|sandy ground|cyclist)\b|街拍|场景', text, re.I):
        return 'scene'
    if re.search(r'worn by model|on.model|\bwearing\b|模特|上身', text, re.I):
        return 'model'
    if re.search(r'\b(?:person|man|woman|customer|worker|rider|traveler|traveller)\b|真人|人物', text, re.I):
        return 'scene'
    if IN_USE.search(text) or re.search(r'\b(?:hand|hands|fingers) (?:attaching|holding|using|adjusting|'
                                         r'opening|pressing|turning)\b', text, re.I):
        return 'detail'
    if re.search(r'detail|close.up|\b(?:open|interior|compartment|lining|pocket|suitcase)\b|细节|局部', text, re.I):
        return 'detail'
    return 'product'


def view_of(kind, alt):
    if kind in ('scene', 'model'):
        return 'lifestyle'
    if kind == 'detail':
        return 'usage' if IN_USE.search(alt) else 'closeup'
    view = re.search(r'\b(front|back|side|rear)(?: three[- ]quarter)? view\b', alt, re.I)
    if view:
        label = view[1].lower()
        return 'back' if label == 'rear' else label
    for view, pattern in [('front', r'\bfront\b|正面'), ('back', r'\b(?:back|rear)\b|背面'),
                          ('side', r'\bside\b|侧面')]:
        if re.search(pattern, alt, re.I):
            return view
    return 'other'


def prioritize(rows):
    """Keep the original product cover. Reserve room for real use ahead of repetitive angles."""
    if len(rows) <= MAX_IMAGES:
        return rows
    by_role = {'product': [], 'model': [], 'scene': [], 'detail': []}
    for row in rows:
        by_role[role(*row)].append(row)
    queue = list(by_role.values())
    return [group[i] for i in range(max(map(len, queue))) for group in queue if i < len(group)]


def discover(url, out, *, images=None, name='', color=''):
    origin = check_url(url)
    page_host = origin.hostname
    hosts = brand_hosts(page_host)
    start = time.monotonic()
    direct = bool(DIRECT_IMAGE.search(origin.path))
    store, attrs = '', {}
    if images is not None or direct:
        # Explicit review assets are an independent input, never an automatic
        # workaround for a blocked store. Verify all sources before the first GET.
        urls = ([url] if direct else []) + many(images)
        if not 1 <= len(urls) <= MAX_IMAGES:
            raise ValueError('请提供 1 至 %s 张品牌商品图。' % MAX_IMAGES)
        for target in urls:
            merchant = image_store(check_url(target, hosts | {SHOPIFY}))
            if merchant and store and merchant != store:
                raise ValueError('请勿混用多家 Shopify 商店的图片。')
            store = store or merchant
        page_url = url
        name, color = clean(name) or '待核对商品图', clean(color)
        rows = [(src, '') for src in urls]
        note = '用户提供的公开图片直链，未从商品页核验名称、款式或授权。'
    else:
        if name or color:
            raise ValueError('仅在直接提供品牌原图时可填写名称或颜色。')
        base = page_host.removeprefix('www.')
        page_url, body, _ = read_public(url, {page_host, base, 'www.' + base}, start)
        if selectors(url) != selectors(page_url):
            raise ValueError('页面跳转改变了所选款式，请核对链接。')
        page = ProductPage()
        page.feed(body.decode('utf-8', 'replace'))
        page.close()
        name, color, rows = gallery(page, page_url, requested_url=url)
        attrs = page.attributes
        rows = prioritize(rows)
        note = '商品原页公开图库'
    directory = Path(out)
    images = directory / 'images'
    if directory.is_symlink() or images.is_symlink():
        raise ValueError('请使用普通本地目录。')
    images.mkdir(parents=True, exist_ok=True)
    result = dict(name=name, url=url, color=color, category=category(name), images=[], source=note, **attrs,
                  page_url=page_url, commercial_authorization=False, usage=REVIEW)
    seen, hashes = set(), set()
    remaining = TOTAL_LIMIT
    for path, alt in rows:
        if len(seen) >= MAX_ATTEMPTS or len(hashes) >= MAX_IMAGES or remaining < 1 or time.monotonic() - start > 150:
            break
        try:
            if not path:
                continue
            target = urljoin(page_url, path)
            merchant = image_store(check_url(target, hosts | {SHOPIFY}))
            if merchant and store and merchant != store:
                continue
            store = store or merchant
            if target in seen:
                continue
            seen.add(target)
            final, data, mime = read_public(target, {SHOPIFY} if merchant else hosts, start,
                                            True, min(remaining, IMAGE_LIMIT))
            remaining -= len(data)
            w, h = dimensions(data, mime)
            if min(w, h) < 280 or max(w, h) > 4 * min(w, h) or w * h > 32_000_000:
                continue
            digest = hashlib.sha256(data).hexdigest()
            if digest in hashes:
                continue
        except RequestError as exc:
            if exc.status in (401, 403, 429):
                break
            continue
        except (OSError, ValueError, http.client.HTTPException, struct.error):
            continue
        hashes.add(digest)
        filename = digest[:20] + '.' + MIMES[mime]
        file = images / filename
        if file.is_symlink():
            raise ValueError('图片路径不能是符号链接。')
        if not file.exists():
            with file.open('xb') as f:
                f.write(data)
        elif file.stat().st_size != len(data) or file.read_bytes() != data:
            raise ValueError('同名文件已存在且内容不同。请换用新目录。')
        kind = role(final, alt, page_url)
        result['images'].append(dict(file='images/' + filename, url=final, alt=alt, role=kind,
                                     view=view_of(kind, alt), width=w, height=h, sha256=digest))
    if not result['images']:
        raise ValueError('未取得符合条件的同品牌公开商品图。没有生成素材清单，请提供本地图。')
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=directory, delete=False) as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
        f.write('\n')
    os.replace(f.name, directory / 'product.json')
    return result


def main():
    parser = argparse.ArgumentParser(description=REVIEW)
    parser.add_argument('--url', required=True)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--image', action='append', help='直接提供同款公开品牌图片链接，可重复。此模式不抓取商品页。')
    parser.add_argument('--name', default='', help='直图模式下由商家提供的商品名。')
    parser.add_argument('--color', default='', help='直图模式下由商家提供的颜色。')
    args = parser.parse_args()
    try:
        result = discover(args.url, args.out, images=args.image, name=args.name, color=args.color)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        parser.exit(1, f'商品图提取未完成。{exc}\n')
    print(args.out / 'product.json', result['name'], result['color'], len(result['images']), '张。', REVIEW)


if __name__ == '__main__':
    main()
