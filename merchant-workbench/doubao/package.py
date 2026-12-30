#!/usr/bin/env python3
"""Assemble Doubao workbench and chat-only packages. Never logs in or uploads."""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import struct
import tempfile
from urllib.parse import urlparse
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
BENCH = BASE / 'merchant-workbench'
CHAT = BASE / 'merchant-plugin'
MANIFEST = Path('com.doubao/workbench/manifest.json')
WEB = MANIFEST.parent / 'web'
ICON = Path('com.doubao/assets/icon.png')
SKILLS = BENCH / 'skills'
DESK = ROOT / 'desk-build'
DESK_BUDGET = 1_300_000
DESK_LIMIT = 3


def require(ok, text):
    if not ok:
        raise ValueError(text)


def put(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file() or path.read_bytes() != payload:
        path.write_bytes(payload)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def safe_files(root):
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if any(s.startswith('.') or s in ('__pycache__', 'node_modules') for s in rel.parts):
            continue
        require(not p.is_symlink(), f'包内不支持符号链接 {rel}')
        if p.is_file() and p.suffix not in ('.pyc','.map'):
            require(not re.search(r'[%:\\?#]', str(rel)), f'资源名称含不支持的字符 {rel}')
            yield p


def update_shared():
    instructions = (SKILLS/'spotdesk-acquisition'/'SKILL.md').read_text(encoding='utf8')
    contacts = instructions[instructions.index('## 找客户并起草开发信'):instructions.index('## 从广告到订单')]
    put(SKILLS/'spotdesk-product-studio'/'scripts'/'contacts.md',
        contacts.replace('./scripts/prospects.py', './prospects.py').encode('utf8'))
    for source, skill, dest in [
        ('blender/merchant.py','product-studio','scripts'),
        *((f'blender/{kind}.py','product-studio','scripts') for kind in ('garment','headphones','shape','jetfan')),
        *((f'production/{task}.py','product-studio','scripts') for task in ('catalog','signals','channels','link_campaign','reels','motion','runtime','review','revise','playbooks','creatives','prospects','local_assets','market_pack','listing_task')),
        *((f'production/{item}','product-studio','scripts') for item in ('start.sh','start.ps1','components.json')),
        *((f'production/{item}','acquisition','scripts') for item in ('prospects.py','catalog.py','runtime.py','components.json','start.sh','start.ps1')),
        ('public/burst.mp3','shot-lab','scripts'),
        ('production/cut.py','shot-lab','scripts'),
        ('production/source.py','shot-lab','scripts'),
        ('blender/landing.py','shot-lab','scripts'),
        ('production/scenes.py','shot-lab','scripts'),
        *((f'public/art/{id}.jpg','product-studio','scripts/openers') for id in ('dive','drift','splash','camp','rocket')),
        *((f'public/art/{id}.jpg','shot-lab','assets') for id in ('dive','drift','splash','camp')),
        ('radar/__init__.py','trend-watch','scripts/radar'),
        ('radar/ideas.py','trend-watch','scripts/radar'),
        ('radar/ideas.json','trend-watch','scripts/radar'),
        ('data/channels.json','store-launch','references'),
        ('data/channels.json','account-review','references'),
    ]:
        put(SKILLS / ('spotdesk-' + skill) / dest / Path(source).name, (ROOT / source).read_bytes())


class Resources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []
        self.scripts = []
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        require(tag != 'base', '请移除 <base> 标签')
        if tag == 'style':
            self.in_style = True
        for key, value in attrs:
            if tag == 'script' and key == 'src':
                self.scripts.append(value)
            if value and key == 'style':
                check_css(value)
            if key in ('src','poster') or (key == 'href' and tag == 'link'):
                if value and not value.startswith('data:'):
                    self.paths.append(value)

    def handle_data(self, data):
        if self.in_style:
            check_css(data)

    def handle_endtag(self, tag):
        if tag == 'style':
            self.in_style = False


def check_css(text):
    # The host signs HTML references but cannot rewrite URLs inside styles.
    urls = re.findall(r'url\(\s*["\x27]?([^)\x27"]+)',text,re.I)
    require(not re.search(r'@import\b',text,re.I) and all(s.startswith('data:') for s in urls),
            '请内联样式中的图片与字体，并移除 @import')


def frontend(folder):
    require((folder/'index.html').is_file(), '请先生成 desk-build/index.html')
    web = {}
    size = 0
    for file in safe_files(folder):
        relative = file.relative_to(folder)
        require(file.suffix.lower() in {'.html','.js','.mjs','.css','.jpg','.jpeg','.png','.webp','.svg','.txt','.json','.mp4','.woff2','.gif','.avif'}, f'请检查随包文件类型 {relative}')
        require(len(web)<DESK_LIMIT, f'首页最多 {DESK_LIMIT} 个文件，请勿混入独立图形工具')
        size += file.stat().st_size
        require(size<=DESK_BUDGET, f'首页资源 {size:,} 字节，超过 {DESK_BUDGET:,} 字节预算')
        web[WEB / relative] = file.read_bytes()
        if file.suffix.lower() == '.css':
            check_css(web[WEB / relative].decode('utf-8'))
    parser = Resources()
    parser.feed(web[WEB / 'index.html'].decode('utf-8'))
    parser.close()
    for src in parser.paths:
        u = urlparse(src)
        require(not (u.scheme or u.netloc or u.query or u.fragment or u.path.startswith('/') or
                     u.path!=src or '..' in Path(src).parts),
                f'首页须使用干净的相对路径 {src}')
        require(WEB / src in web, f'HTML 引用缺失 {src}')
    if parser.scripts:
        require(parser.scripts in (['./desk.js'], ['desk.js']), '首页须直接加载唯一脚本 desk.js')
        js = web[WEB/'desk.js']
    else:
        require(len(web) == 1, '内联首页不得依赖外部文件')
        js = b''.join(re.findall(rb'<script>(.*?)</script>', web[WEB/'index.html'], re.S | re.I))
    require(b'ui/initialize' in js and (parser.scripts or b'ui/notifications/initialized' in js),
            '首页缺少 MCP Apps 初始化协议')
    return web


# Doubao caches same-name skills across workbenches. Version the installed
# studio identifier while keeping the source folder stable for maintainers.
STUDIO = 'spotdesk-product-studio'
STUDIO_INSTALL = STUDIO + '-531'

ACQUISITION = 'spotdesk-acquisition'
ACQUISITION_INSTALL = ACQUISITION + '-531'

def installed_name(text):
    return text.replace(STUDIO, STUDIO_INSTALL).replace(ACQUISITION, ACQUISITION_INSTALL)

def studio_names(data):
    return installed_name(data.decode('utf8')).encode('utf8')

def prepare(with_web=True, folder=DESK, *, overlay=False):
    update_shared()
    icon = (BENCH / ICON).read_bytes()
    require(icon[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',icon[16:24]) == (512,512)
            and len(icon) <= 500000, '主图标必须为 512×512 PNG 且不超过 500 KB')
    meta = json.loads((BENCH/'plugin.json').read_text(encoding='utf8'))
    meta.pop('id', None)
    meta.pop('publicationType', None)
    require(re.fullmatch(r'\d+\.\d+\.\d+', meta['version']), '请使用三段式版本')
    require(meta['extensions']['com.doubao']['icon'] == './'+str(ICON), '请核对图标引用')
    package = {Path('plugin.json'): encode(meta), ICON: icon}
    skill_names = set()
    for file in safe_files(SKILLS):
        if file.relative_to(SKILLS).parts[0] not in {STUDIO,ACQUISITION}:
            continue
        if file.name == 'SKILL.md':
            name = file.parent.name
            skill_names.add(name)
            text = file.read_text(encoding='utf8')
            front = text.split('---',2)[1]
            require(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', name) and len(name)<=64, name)
            require(f'name: {name}\n' in front and file.parent.parent == SKILLS, f'技能名不一致 {name}')
            for field, limit in [('name',64),('description',300),('display_name',128),('display_description',1024)]:
                matches = re.findall(r'^[ ]*'+field+r': ([^\n]+)$',front,re.M)
                require(len(matches)==1 and matches[0].strip() and len(matches[0])<=limit, f'技能字段异常 {name}/{field}')
            for ref in re.findall(r'\]\((\./[^)]+)\)',text):
                require('..' not in Path(ref).parts and (file.parent/ref).is_file(), f'附录未找到 {name}/{ref}')
        target = Path(installed_name(file.relative_to(BENCH).as_posix()))
        package[target] = studio_names(file.read_bytes()) if file.name == 'SKILL.md' else file.read_bytes()
    skill_names = {installed_name(n) for n in skill_names}
    require(skill_names=={STUDIO_INSTALL,ACQUISITION_INSTALL}, '只安装营销和获客两项技能')
    chat = {}
    chat_meta = json.loads(encode(meta))
    chat_meta['name'] = 'spotdesk-chat'
    chat_ext = chat_meta['extensions']['com.doubao']
    chat_ext.pop('banner', None)
    chat_ext['displayName'] = {'zh':'跨境营销助手','en':'Cross-border Marketing Assistant'}
    chat_ext['displayDescription']['zh'] = '用商品图片、规格和同款链接生成上架与营销素材，或核对海外企业并写开发信。'
    for path, data in package.items():
        if path == Path('plugin.json'):
            data = encode(chat_meta)
        if path.parts[0] == 'skills':
            path = Path('skills') / path.parts[1].replace('spotdesk-', 'spotdesk-chat-',1) / Path(*path.parts[2:])
            if path.name == 'SKILL.md':
                data = data.replace(b'spotdesk-',b'spotdesk-chat-')
        chat[path] = data
        if not overlay:
            put(CHAT/path,data)
    if with_web:
        package[MANIFEST] = studio_names((BENCH/MANIFEST).read_bytes())
        cfg = json.loads(package[MANIFEST])
        recs = cfg['reconfig']['recommendations']['persistent']
        require([item['action']['target']['name'] for item in recs]==[STUDIO_INSTALL, ACQUISITION_INSTALL] and
                all(item['action']['target']['name'] in skill_names for item in recs),
                '推荐入口与技能目录不一致')
        require(len({item['id'] for item in recs})==len(recs), '重复的推荐入口')
        require(cfg['schemaVersion']=='1.0','工作台协议版本不符')
        if overlay:
            # This variant has no local web dependency and a distinct identity.
            cfg['reconfig']['home']={'mode':'overlay','welcome':{'title':'贴商品链接，做营销素材或找海外客户'}}
            meta['name']+='-overlay'
            label=meta['extensions']['com.doubao']['displayName']
            label['zh']+=' · 兼容版'
            label['en']+=' (Compatibility)'
            package[Path('plugin.json')]=encode(meta)
            package[MANIFEST]=encode(cfg)
        else:
            home = cfg['reconfig']['home']
            entry = home['entrypoint']
            target = entry['target']
            require(home['mode']=='takeover' and home['conversationOpenMode']=='conversation-page' and
                    entry['type']=='global' and target['type']=='html' and target['html']['path']=='web/index.html',
                    '请核对自定义首页及会话入口')
            require(target['html'].get('permissions')=={'clipboardWrite':{}},'首页只申请剪贴板写入')
            web = frontend(folder)
            package.update(web)
            print(f'Workbench homepage: {len(web)} files, {sum(map(len,web.values())):,} bytes')
        require(len(package[MANIFEST])<65536,'请保持工作台清单简短')
    return package, chat


def archive(name, data):
    require(len(data)<=1024,'ZIP 超过 1024 项')
    size = sum(len(blob) for blob in data.values())
    require(size<=16000000, f'总量 {size} 字节超过 16 MB')
    for path, blob in data.items():
        require(len(blob)<=2000000, f'{path} 解压后 {len(blob)} 字节，超过 2 MB')
    target = BASE/(name+'.zip')
    with tempfile.TemporaryDirectory(dir=BASE) as td:
        output = Path(td) / target.name
        with ZipFile(output,'w',compression=ZIP_DEFLATED) as z:
            for path, blob in sorted(data.items()):
                item = ZipInfo(path.as_posix(), date_time=(2026,1,1,0,0,0))
                item.external_attr = 0o100644 << 16
                z.writestr(item,blob,compress_type=ZIP_DEFLATED,compresslevel=9)
        with ZipFile(output) as z:
            require(z.testzip() is None and output.stat().st_size <= 16000000,'ZIP 校验失败')
            require('plugin.json' in z.namelist() and 'project.json' not in z.namelist(), '包根目录无效')
        os.replace(output,target)
    print(f'{target.name}  {len(data)} files  {size:,} bytes  ZIP {target.stat().st_size:,} bytes')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--chat-only',action='store_true')
    mode.add_argument('--overlay-only',action='store_true',help='只构建 merchant-workbench-overlay.zip 兼容版')
    ap.add_argument('--web-dir',type=Path,default=DESK)
    args = ap.parse_args()
    wb, plugin = prepare(not args.chat_only, args.web_dir.resolve(), overlay=args.overlay_only)
    if args.overlay_only:
        archive('merchant-workbench-overlay',wb)
    else:
        archive('merchant-plugin',plugin)
        if not args.chat_only:
            archive('merchant-workbench',wb)
