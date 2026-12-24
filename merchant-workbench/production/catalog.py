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
    return {host, base, 'www.' + base, *[prefix + '.' + base for prefix in
                                        ('images', 'img', 'cdn', 'media', 'static', 'dis')]}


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
    for _ in range(4):
        p = check_url(url, hosts)
        if NOT_IMAGE.search(unquote(p.path)) or (image and EXCLUDE.search(unquote(p.path))):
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


def image_urls(value):
    for obj in value if isinstance(value, list) else [value]:
        if isinstance(obj, dict):
            obj = obj.get('contentUrl') or obj.get('url')
        if isinstance(obj, str) and obj:
            yield obj


EXCLUDE = re.compile(r'logo|recommend|related|cross.sell|upsell|also.like|recently|suggest|thumbnail|'
                     r'product.card|review|newsletter|footer|favicon|payment|swatch|banner|sprite|icon|'
                     r'placeholder|tracking|avatar|badge|1x1\.|猜你喜欢|推荐|相似商品', re.I)
GALLERY = re.compile(r'gallery|product[_. -]?(?:image|media|photo|slider)|pdp.image|product__media', re.I)
VOID = set('img source br hr meta link input area base col embed param track wbr'.split())


class ProductPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.items, self.images = [], [], []
        self.meta, self.heading, self.schema = {}, '', None

    def handle_starttag(self, tag, attrs):
        a = {k: v or '' for k, v in attrs}
        label = ' '.join([tag, a.get('class', ''), a.get('id', '')])[:350]
        if tag == 'meta':
            self.meta.setdefault(a.get('property', a.get('name', '')).lower(), a.get('content', ''))
        if tag == 'script' and 'application/ld+json' in a.get('type', '').lower():
            self.schema = ''
        if tag == 'img' and len(self.images) < 100:
            context = ' '.join(v for _, v in self.stack[-12:]) + ' ' + label
            alt = clean(a.get('alt'))
            if (EXCLUDE.search(context + ' ' + alt)
                    or re.search(r'\b(?:nav|header|aside|footer)\b', context, re.I)):
                return
            if GALLERY.search(context + ' ' + alt) or a.get('itemprop') == 'image':
                src = a.get('data-zoom-image') or a.get('data-src') or a.get('data-lazy-src') or a.get('src')
                if src:
                    self.images.append((src, alt))
        if tag not in VOID:
            if len(self.stack) > 256:
                raise ValueError('商品页嵌套过深。')
            self.stack.append((tag, label))

    def handle_endtag(self, tag):
        if tag == 'script' and self.schema is not None:
            try:
                payload = json.loads(self.schema)
                for obj in payload if isinstance(payload, list) else [payload]:
                    if isinstance(obj, dict):
                        graph = obj.get('@graph', [obj])
                        if isinstance(graph, list):
                            self.items.extend(o for o in graph if isinstance(o, dict)
                                              and o.get('@type') in ('Product', 'ProductGroup'))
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
        elif any(t == 'h1' for t, _ in self.stack[-4:]) and len(self.heading) < 220:
            self.heading += text


def category(name):
    if re.search(r'headphones?|headsets?|earbuds?|earphones?|耳机|ヘッドホン|kopfhörer', name, re.I):
        return 'headphones'
    if re.search(r'\b(?:jacket|coat|fleece|sweater|hoodie|dress|shirt|jeans|pants|pullover|blazer)\b|外套|夹克|衬衫|上衣|连衣裙', name, re.I):
        return 'garment'
    return 'other'


def gallery(page, url):
    heading = clean(page.heading)
    product = next((o for o in page.items if clean(o.get('name')) == heading), None)
    if product is None:
        product = page.items[0] if len(page.items) == 1 else {}
    name = clean(product.get('name')) or heading or clean(page.meta.get('og:title'))
    variant = {}
    params = parse_qs(urlsplit(url).query)
    code = params.get('color', params.get('variant', ['']))[0]
    variants = product.get('hasVariant', [])
    if isinstance(variants, list) and code:
        for obj in variants:
            if not isinstance(obj, dict) or not isinstance(obj.get('url'), str):
                continue
            loc = urlsplit(obj['url'])
            pairs = {**parse_qs(loc.query), **parse_qs(loc.fragment)}
            if any(code in pairs.get(k, []) for k in ['attr', 'color', 'variant']):
                variant = obj
                break
    chosen = list(image_urls(variant.get('image')))
    color = clean(variant.get('color')) or clean(product.get('color')) or clean(page.meta.get('product:color'))
    rows = page.images[:]
    if chosen:
        # A gallery for a different variant must not be presented as the selected color.
        if rows and urljoin(url, rows[0][0]) != urljoin(url, chosen[0]):
            rows = []
        if not rows:
            rows.append((chosen[0], ''))
    elif product:
        rows.extend((src, '') for src in image_urls(product.get('image')))
    if not rows and page.meta.get('og:type', '').lower().startswith('product'):
        rows.append((page.meta.get('og:image', ''), clean(page.meta.get('og:image:alt'))))
    if not name or not rows:
        raise ValueError('没有识别到公开商品图库。请直接提供商品图或可公开访问的商品详情页。')
    return name, color, rows


def patagonia_gallery(url):
    """Brand's public gallery format. Never report a missing image as downloaded."""
    p = urlsplit(url)
    style = re.fullmatch(r'/product/([a-z0-9-]+)/(\d{5})\.html', p.path)
    if p.hostname != 'www.patagonia.com' or not style:
        raise ValueError('页面维护中。请稍后再试或提供原图。')
    slug, sku = style.groups()
    code = parse_qs(p.query).get('dwvar_' + sku + '_color', [''])[0]
    if not re.fullmatch(r'[A-Z0-9]{2,6}', code):
        raise ValueError('页面维护中，且链接未明确指定商品色号。')
    # Public image root observed on the official product listing. Its revision
    # can expire; reject unavailable URLs rather than substituting similar SKUs.
    base = ('https://dis.patagonia.com/dw/image/v2/BDJB_PRD/on/demandware.static/-/'
            'Sites-patagonia-master/default/dw31d0e367/images/hi-res/')
    params = '?bgcolor=f3f4ef&q=95&sfrm=png&sh=768&sw=768'
    files = [(base + sku + '_' + code + angle + '.jpg' + params, '')
             for angle in ('', '_MO1', '_MO2', '_MO3')]
    name = slug.replace('-', ' ').title().replace('Mens ', "Men's ").replace('Womens ', "Women's ")
    return name, 'Stonewash' if code == 'STH' else code, files


# This gallery supplies only "Product Image" as alt text. These asset IDs were
# visually checked on the Forest Green page. Never infer a role by list index:
# a missing download or a reordered gallery must not relabel another product.
FAIRBUDS_ROLES = {
    (892, 3): 'detail', (893, 4): 'detail', (902, 7): 'scene',
    (903, 8): 'model', (904, 9): 'model', (905, 10): 'model',
}


def role(url, alt, page_url=''):
    page = urlsplit(page_url)
    image = urlsplit(url)
    if (page.hostname == image.hostname == 'www.fairphone.com'
            and page.path == '/shop/buy-fairbuds-xl-1968'
            and parse_qs(page.query).get('color') == ['237']):
        entry = re.fullmatch(r'/web/image/product\.image/(\d{1,6})/image_1920/'
                             r'fairbuds-xl-headphones-(\d{1,2})\.webp', image.path)
        if entry:
            return FAIRBUDS_ROLES.get(tuple(map(int, entry.groups())), 'product')
    text = urlsplit(url).path + ' ' + alt
    if re.search(r'_MO\d|worn by model|on.model|模特|上身', text, re.I):
        return 'model'
    if re.search(r'detail|close.up|细节|局部', text, re.I):
        return 'detail'
    return 'product'


def discover(url, out):
    page_host = check_url(url).hostname
    hosts = brand_hosts(page_host)
    start = time.monotonic()
    page_url, body, _ = fetch(url, {page_host, page_host.removeprefix('www.'), 'www.' + page_host.removeprefix('www.')})
    html = body.decode('utf-8', 'replace')
    note = '商品原页公开图库'
    if re.search(r'system maintenance is\s+in progress', html, re.I):
        name, color, rows = patagonia_gallery(page_url)
        note = '原页维护。名称据链接整理，按款号与色号查询品牌公开图库，未从原页取得图片说明。'
    else:
        page = ProductPage()
        page.feed(html)
        page.close()
        name, color, rows = gallery(page, page_url)
    directory = Path(out)
    images = directory / 'images'
    if directory.is_symlink() or images.is_symlink():
        raise ValueError('请使用普通本地目录。')
    images.mkdir(parents=True, exist_ok=True)
    result = dict(name=name, url=url, color=color, category=category(name), images=[], source=note,
                  page_url=page_url, commercial_authorization=False, usage=REVIEW)
    seen, hashes = set(), set()
    remaining = TOTAL_LIMIT
    for path, alt in rows:
        if len(seen) >= MAX_ATTEMPTS or len(hashes) >= MAX_IMAGES or remaining < 1 or time.monotonic() - start > 150:
            break
        try:
            if not path or EXCLUDE.search(unquote(urlsplit(path).path)) or NOT_IMAGE.search(unquote(urlsplit(path).path)):
                continue
            target = urljoin(page_url, path)
            check_url(target, hosts)
            if target in seen:
                continue
            seen.add(target)
            final, data, mime = fetch(target, hosts, True, min(remaining, IMAGE_LIMIT))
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
        result['images'].append(dict(file='images/' + filename, url=final, alt=alt, role=role(final, alt, page_url),
                                     width=w, height=h, sha256=digest))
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
    args = parser.parse_args()
    try:
        result = discover(args.url, args.out)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        parser.exit(1, f'商品图提取未完成。{exc}\n')
    print(args.out / 'product.json', result['name'], result['color'], len(result['images']), '张。', REVIEW)


if __name__ == '__main__':
    main()
