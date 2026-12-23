"""Collect unreviewed background candidates from Wikimedia Commons over pinned HTTPS."""
import argparse
from datetime import datetime, timezone
import hashlib
import html
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
import sys
import time
from urllib.parse import urlencode, urlsplit, unquote

API = 'commons.wikimedia.org'
CDN = 'upload.wikimedia.org'
MAX_IMAGE = 16 * 1024**2
FIELDS = 'License|LicenseUrl|LicenseShortName|Copyrighted|Restrictions|Artist'
LICENSES = {'pd': 'Public domain', 'cc-zero':'CC0'}


def public_address(host):
    if host not in (API, CDN):
        raise ValueError('仅连接维基共享资源官方站点。')
    addresses = []
    for family, kind, _, _, addr in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip,'ipv4_mapped',None):
            raise ValueError('站点未解析到可信的公网地址。')
        addresses.append((family,kind,addr))
    if not addresses:
        raise ValueError('暂时未能访问维基共享资源。')
    return sorted(addresses, key=lambda a: a[0]!=socket.AF_INET)[0]


def fetch(host, path, mime, maximum):
    if not path.startswith('/') or path.startswith('//') or re.search(r'[\x00-\x20\\]', path):
        raise ValueError('无效的资源地址。')
    family, kind, addr = public_address(host)
    # Connect directly to the checked IP. TLS still validates the original domain.
    # No browser cookies, local proxies, redirects, API keys or user headers.
    context = ssl.create_default_context()
    with socket.socket(family,kind) as sock:
        sock.settimeout(16)
        sock.connect(addr)
        with context.wrap_socket(sock,server_hostname=host) as tls:
            request = f'GET {path} HTTP/1.1\r\nHost: {host}\r\nAccept: {mime}\r\n' \
                      'User-Agent: MerchantStudio/1.0 (merchant backdrop search; https://github.com/zysen1)\r\n' \
                      'Connection: close\r\n\r\n'
            tls.sendall(request.encode('ascii'))
            with http.client.HTTPResponse(tls) as response:
                response.begin()
                if response.status!=200 or response.headers.get_content_type()!=mime:
                    raise ValueError(f'素材站点未提供可用内容，HTTP {response.status}。')
                if int(response.headers.get('Content-Length','0'))>maximum:
                    raise ValueError('远程文件超出大小限制。')
                started = time.monotonic()
                data = bytearray()
                while len(data) <= maximum:
                    chunk = response.read1(min(65536, maximum+1-len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if time.monotonic()-started > 24:
                        raise ValueError('素材站点响应超时。')
                if len(data)>maximum:
                    raise ValueError('远程文件超出大小限制。')
                return bytes(data)


def query_text(query):
    query = ' '.join(query.split())
    if not re.fullmatch(r'[a-zA-Z\u3400-\u9fff][a-zA-Z\u3400-\u9fff -]{0,45}',query) or \
            re.search(r'(?i)password|token|cookie|secret|bearer|authorization|api[- ]?key|密码|密钥|令牌',query):
        raise ValueError('仅填写可公开的配景关键词，例如 forest 或 mountain lake。不要包含链接、账号或密钥。')
    return query


def results(query):
    # Prefix lookup avoids relying on the availability of a full-text search index.
    prefix = query[0].upper()+query[1:].replace(' ','_') + ('_' if ' ' not in query else '')
    params = dict(action='query',generator='allimages',gaiprefix=prefix,gailimit=50,prop='imageinfo',
                  iiprop='url|extmetadata|mime|size',iiextmetadatafilter=FIELDS,format='json',formatversion=2)
    payload = json.loads(fetch(API,'/w/api.php?'+urlencode(params),'application/json',2*1024**2))
    if 'error' in payload:
        raise ValueError('素材站点目前繁忙，请稍后重试或直接使用本地素材。')
    return payload.get('query',{}).get('pages',[])


def checked_path(url, host):
    u = urlsplit(url)
    if u.scheme!='https' or u.netloc!=host or u.fragment or len(url)>1800:
        raise ValueError('材料来源地址不匹配。')
    if host==CDN:
        if not re.fullmatch(r'/wikipedia/commons/[0-9a-f]/[0-9a-f]{2}/[^/]+\.jpe?g',u.path,re.I):
            raise ValueError('仅支持官方原图地址。')
        if '/' in unquote(u.path.rsplit('/',1)[-1]) or '\\' in unquote(u.path):
            raise ValueError('文件名无效。')
    elif host!=API or not u.path.startswith('/wiki/File:'):
        raise ValueError('原始说明页无效。')
    return u.path


def candidate(page):
    if re.search(r'\b(cover|logo|seal|portraits?|maps?|cartoons?|illustrations?|posters?|'
                 r'chariot|accident|war|persons?|children|crowds?|signs?|book|drawn|system)\b',
                 page['title'], re.I):
        return
    info = page['imageinfo'][0]
    if info.get('mime')!='image/jpeg' or not 0<info['size']<=MAX_IMAGE:
        return
    w,h = info['width'],info['height']
    if min(w,h)<640 or w*h>36000000 or max(w/h,h/w)>3:
        return
    meta = info['extmetadata']
    def field(k):
        return meta.get(k,{}).get('value')
    license_id = field('License')
    if license_id not in LICENSES or field('Copyrighted')!='False' or field('Restrictions')!='':
        return
    if field('LicenseShortName')!=LICENSES[license_id]:
        return
    license_url = field('LicenseUrl')
    if license_id=='cc-zero' and not re.fullmatch(
            r'https?://creativecommons\.org/publicdomain/zero/1\.0/?',license_url or ''):
        return
    if license_id=='pd' and license_url and not re.fullmatch(
            r'https?://creativecommons\.org/publicdomain/mark/1\.0/?',license_url):
        return
    image_path = checked_path(info['url'],CDN)
    page_path = checked_path(info['descriptionurl'],API)
    author = ' '.join(html.unescape(re.sub('<[^>]*>', ' ',field('Artist') or '')).split())[:180]
    return {'title':str(page['title'])[:220], 'author':author,
            'page':'https://'+API+page_path, 'url':'https://'+CDN+image_path,
            'license':LICENSES[license_id], 'license_url':license_url,
            'width':w,'height':h,'bytes':info['size']}


def jpeg_size(data):
    if not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
        raise ValueError('下载的文件不是完整 JPEG。')
    at = 2
    while at+9<len(data) and data[at]==255:
        marker = data[at+1]
        size = int.from_bytes(data[at+2:at+4],'big')
        if size<2 or at+2+size>len(data) or marker==218:
            break
        if marker in (192,193,194):
            return int.from_bytes(data[at+7:at+9],'big'),int.from_bytes(data[at+5:at+7],'big')
        at += 2+size
    raise ValueError('无法确认 JPEG 尺寸。')


def image_blob(item):
    path = checked_path(item['url'], CDN)
    # Ask only for a standard Commons preview when an original is unnecessarily large.
    if item['width'] > 1280:
        path = path.replace('/commons/', '/commons/thumb/') + '/1280px-' + path.rsplit('/', 1)[1]
        expected = (1280, round(1280 * item['height']/item['width']))
    else:
        expected = (item['width'], item['height'])
    data = fetch(CDN,path,'image/jpeg',MAX_IMAGE)
    width, height = jpeg_size(data)
    if width!=expected[0] or abs(height-expected[1])>1:
        raise ValueError('配景与许可记录中的尺寸不一致。')
    item.update(download_url='https://'+CDN+path, saved_width=width, saved_height=height, saved_bytes=len(data))
    return data


def download(query, out, limit):
    if str(out).startswith(('//','\\\\')) or '://' in str(out):
        raise ValueError('请使用本地配景目录。')
    out = Path(out).expanduser().absolute()
    if out.exists():
        raise ValueError('配景目录已存在，请选用新目录。')
    query = query_text(query)
    options = []
    for page in results(query):
        try:
            item = candidate(page)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError):
            continue
        if item:
            options.append(item)
    options.sort(key=lambda i: (i['license']!='CC0', i['width']>i['height'], -min(i['width'],i['height'])))
    entries = []
    blobs = []
    errors = 0
    for item in options[:limit+3]:
        if len(entries)>=limit:
            break
        try:
            time.sleep(.55)
            data = image_blob(item)
        except (ValueError, OSError, http.client.HTTPException):
            errors += 1
            continue
        sha = hashlib.sha256(data).hexdigest()
        if any(i['sha256']==sha for i in entries):
            continue
        name = f'scene-{len(entries)+1:02}.jpg'
        item.update(file=name, sha256=sha, status='needs_review',
                    checked_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
        entries.append(item)
        blobs.append(data)
    if not entries:
        if errors:
            raise ValueError('候选图片未能下载或核对，请重试或使用自己的商品图。')
        raise ValueError('没有找到许可明确的配景。请换成简短的英文场景词，或使用本地素材。')
    out.mkdir(parents=True)
    for entry, data in zip(entries,blobs):
        (out/entry['file']).write_bytes(data)
    (out/'sources.json').write_text(json.dumps({'query':query,'images':entries},ensure_ascii=False,indent=2)+'\n',
                                    encoding='utf8')
    return {'ok':True,'directory':str(out),'count':len(entries),'status':'needs_review',
            'tip':'请逐图确认原始页面、授权范围、人物及标识后，再选择用于背景。'}


def main(argv=None):
    p = argparse.ArgumentParser(description='从维基共享资源检索 CC0 或公有领域标记的候选配景。')
    p.add_argument('--query',required=True,help='可公开的场景词，如 forest')
    p.add_argument('--out',required=True,help='新的候选配景目录')
    p.add_argument('--limit',type=int,choices=range(1,6),default=3)
    a = p.parse_args(argv)
    return download(a.query,a.out,a.limit)


if __name__=='__main__':
    try:
        print(json.dumps(main(),ensure_ascii=False))
    except (ValueError, OSError, http.client.HTTPException, TypeError, AttributeError) as e:
        print(json.dumps({'ok':False,'error':str(e)},ensure_ascii=False),file=sys.stderr)
        sys.exit(1)

