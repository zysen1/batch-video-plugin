#!/usr/bin/env python3
"""将本项目的个人版 ZIP 制作为企业自建工作台 ZIP，不上传、不连接服务。"""
import argparse
import json
from pathlib import Path
import re
import shutil
import stat
import tempfile
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED


HERE = Path(__file__).resolve().parent
BASE = HERE.parent / '交付' / '跨境电商海外营销工作台.zip'
EXAMPLE = HERE / 'example'
AUTH = 'com.doubao/auth/projects.json'
WB = 'com.doubao/workbench/'
INDEX = WB + 'web/index.html'
META = b'<meta name="merchant-sync" content="projects">'


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def endpoint(url):
    require(url.isascii() and not re.search(r'[\x00-\x20\x7f?#@\\%]', url),
            '请输入不带凭据、查询参数或片段的 HTTPS 域名。')
    u = urlsplit(url)
    host = u.hostname or ''
    require(u.scheme == 'https' and 1 < len(host) <= 253 and '.' in host
            and not host.endswith(('.localhost', '.local'))
            and re.fullmatch(r'[a-z][a-z0-9-]*', host.split('.')[-1])
            and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part)
                    for part in host.split('.'))
            and not u.netloc.endswith(':') and u.port != 0,
            '请输入真实的 HTTPS 域名，勿使用本机地址或 IP。')
    path = '/mcp' if u.path in ('', '/') else u.path
    require(re.fullmatch(r'/[a-zA-Z0-9./_~-]+', path) and '//' not in path
            and not {'.', '..'}.intersection(path.split('/')), '请核对服务路径。')
    return 'https://' + u.netloc.lower() + path


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def personal(path):
    require(path.stat().st_size <= 16_000_000, '原包超过 16 MB。')
    with ZipFile(path) as z:
        entries = z.infolist()
        require(len(entries) <= 1024 and sum(i.file_size for i in entries) <= 16_000_000,
                '输入 ZIP 超过工作台文件数或体积限制。')
        files = {}
        names = set()
        for info in entries:
            key = info.filename
            require(info.file_size <= 2_000_000 and not info.flag_bits & 1
                    and info.compress_type in (ZIP_DEFLATED, ZIP_STORED)
                    and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                    and not re.search(r'[\x00-\x1f\\%:?#]', key)
                    and all(p and not p.startswith('.') for p in key.split('/'))
                    and key.casefold() not in names, 'ZIP 包含无效、重复或超限的文件。')
            require(key in ('plugin.json', 'com.doubao/assets/icon.png')
                    or key.startswith(('skills/', WB)), '请使用本项目生成的个人版 ZIP。')
            names.add(key.casefold())
            files[key] = z.read(info)
    return files


def build(url, source, output):
    service = endpoint(url)
    require(output.suffix.lower() == '.zip' and output.resolve() != source.resolve(),
            '输出必须是另一个 ZIP 文件。')
    files = personal(source)
    plugin = json.loads(files['plugin.json'])
    ext = plugin['extensions']['com.doubao']
    require('mcpServers' not in ext and 'id' not in plugin and 'publicationType' not in plugin,
            '只接受未绑定发布身份和 MCP 服务的本项目个人包。')
    manifest = json.loads(files[WB + 'manifest.json'])
    html = manifest['reconfig']['home']['entrypoint']['target']['html']
    page = files[INDEX]
    require(html.get('path') == 'web/index.html' and not html.get('startupCalls')
            and b'<head>' in page and b'merchant-sync' not in page, '首页入口不匹配或已启用企业同步。')
    bundle = files.get(WB + 'web/app.js', b'')
    require(all(s in bundle for s in (b'merchant-sync', b'project_read', b'project_write')),
            '个人版未包含企业同步功能，请使用已支持企业同步的新版 ZIP。')
    files[INDEX] = page.replace(b'<head>', b'<head>' + META, 1)
    plugin['name'] = 'overseas-marketing-enterprise'
    ext['displayName'] = {'zh': '海外营销工作台 · 企业版', 'en': 'Overseas Marketing for Teams'}
    ext['displayDescription'] = {
        'zh': '从商品开始做海外营销。连接企业项目服务后，自动保存图片、草稿、复盘数据和工作位置。',
        'en': 'Plan campaigns and resume your products, drafts and reports on the company server.',
    }
    patch = json.loads((EXAMPLE / 'plugin.patch.json').read_bytes())
    ext['mcpServers'] = patch['extensions']['com.doubao']['mcpServers']
    files['plugin.json'] = encode(plugin)
    mcp = json.loads((EXAMPLE / 'mcp.json').read_bytes())
    mcp['mcpServers']['projects']['url'] = service
    files['mcp.json'] = encode(mcp)
    files[AUTH] = (EXAMPLE / AUTH).read_bytes()
    auth = json.loads(files[AUTH])
    require(auth['injections'] == [{'target': 'header', 'name': 'Authorization',
                                   'value': 'Bearer ${projectToken}'}]
            and auth['credentials'][0]['secret'] and auth['credentials'][0]['id'] == 'projectToken',
            '企业凭据声明异常，请恢复示例配置。')
    require(len(files) <= 1024 and max(map(len, files.values())) <= 2_000_000
            and sum(map(len, files.values())) <= 16_000_000
            and sum(len(b) for k, b in files.items() if k.startswith(WB)) <= 5 * 1024 * 1024,
            '生成后的工作台超出平台限制。')
    with tempfile.TemporaryFile() as tmp:
        with ZipFile(tmp, 'w') as z:
            for k, v in sorted(files.items()):
                entry = ZipInfo(k, (2026, 1, 1, 0, 0, 0))
                entry.external_attr = 0o100644 << 16
                z.writestr(entry, v, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(tmp) as z:
            require(z.testzip() is None and z.read(INDEX).count(META) == 1, '生成后 ZIP 校验失败。')
        tmp.seek(0)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('xb') as out:
            try:
                shutil.copyfileobj(tmp, out)
            except OSError:
                output.unlink(missing_ok=True)
                raise
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('endpoint', nargs='?', help='企业 HTTPS 域名或 MCP 完整路径')
    parser.add_argument('--url', help='企业 HTTPS 域名或 MCP 完整路径')
    parser.add_argument('--input', '--base', type=Path, default=BASE, help='个人工作台 ZIP')
    parser.add_argument('--output', '-o', type=Path, help='另存为新的企业版 ZIP')
    args = parser.parse_args()
    if bool(args.url) == bool(args.endpoint):
        parser.error('请指定一个企业 HTTPS 地址。')
    target = args.output or args.input.with_name('跨境电商海外营销工作台-企业版.zip')
    try:
        build(args.url or args.endpoint, args.input, target)
    except FileExistsError:
        parser.error('输出已经存在，请用 --output 另选新文件名。')
    except (ValueError, BadZipFile, OSError, KeyError, TypeError, AttributeError, IndexError) as error:
        parser.error(str(error) if type(error) is ValueError else '文件读取失败，请检查个人 ZIP 和输出目录。')
    print('已生成企业自建工作台', target)
