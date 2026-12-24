#!/usr/bin/env python3
"""Assemble Doubao workbench and chat-only packages. Never logs in or uploads."""
import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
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
    for source, skill, dest in [
        ('blender/merchant.py','product-studio','scripts'),
        *((f'blender/{kind}.py','product-studio','scripts') for kind in ('garment','headphones','shape')),
        *((f'production/{task}.py','product-studio','scripts') for task in ('catalog','signals','channels','link_campaign','reels','runtime','review')),
        *((f'production/{item}','product-studio','scripts') for item in ('start.sh','start.ps1','components.json')),
        ('public/burst.mp3','shot-lab','scripts'),
        ('production/cut.py','shot-lab','scripts'),
        ('production/source.py','shot-lab','scripts'),
        ('blender/landing.py','shot-lab','scripts'),
        ('production/scenes.py','shot-lab','scripts'),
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

    def handle_starttag(self, tag, attrs):
        require(tag != 'base', '请移除 <base> 标签')
        for key, value in attrs:
            if key in ('src','poster') or (key == 'href' and tag == 'link'):
                if value and not value.startswith('data:'):
                    self.paths.append(value)


def frontend(folder):
    require((folder/'index.html').is_file(), '请先生成 native-build/index.html')
    web = {}
    for file in safe_files(folder):
        relative = file.relative_to(folder)
        require(file.suffix.lower() in {'.html','.js','.mjs','.css','.jpg','.jpeg','.png','.webp','.svg','.txt','.json','.mp4','.woff2','.gif','.avif'}, f'请检查随包文件类型 {relative}')
        web[WEB / relative] = file.read_bytes()
        if file.suffix == '.css':
            urls = re.findall(r'url\(\s*["\x27]?([^\)\x27"]+)',file.read_text(encoding='utf8'))
            require(all(s.startswith('data:') for s in urls), f'请内联 CSS 中的外部静态引用 {relative}')
    parser = Resources()
    parser.feed(web[WEB / 'index.html'].decode('utf-8'))
    for src in parser.paths:
        u = urlparse(src)
        require(not (u.scheme or u.netloc or u.query or u.fragment or u.path.startswith('/') or '..' in Path(src).parts),
                f'首页须使用干净的相对路径 {src}')
        require(WEB / src in web, f'HTML 引用缺失 {src}')
    require(any(p.endswith('.js') or p.endswith('.mjs') for p in parser.paths), '未引用宿主 SDK 入口')
    return web


# Doubao caches same-name skills across workbenches. Version the installed
# studio identifier while keeping the source folder stable for maintainers.
STUDIO = 'spotdesk-product-studio'
STUDIO_INSTALL = STUDIO + '-441'

def studio_names(data):
    return data.replace(STUDIO.encode(), STUDIO_INSTALL.encode())

def prepare(with_web=True, folder=ROOT / 'native-build'):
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
        target = Path(file.relative_to(BENCH).as_posix().replace(STUDIO, STUDIO_INSTALL))
        package[target] = studio_names(file.read_bytes()) if file.name == 'SKILL.md' else file.read_bytes()
    skill_names = {n.replace(STUDIO, STUDIO_INSTALL) for n in skill_names}
    require(len(skill_names)==8, '本工作台应提供 8 个技能')
    chat = {}
    chat_meta = json.loads(encode(meta))
    chat_meta['name'] = 'spotdesk-chat'
    chat_ext = chat_meta['extensions']['com.doubao']
    chat_ext.pop('banner', None)
    chat_ext['displayName'] = {'zh':'跨境营销助手','en':'Cross-border Marketing Assistant'}
    chat_ext['displayDescription']['zh'] = '在豆包对话中使用推广计划、广告与沟通、商品建档、热点、分镜、社媒、店铺上新与获客归因八项技能。'
    for path, data in package.items():
        if path == Path('plugin.json'):
            data = encode(chat_meta)
        if path.parts[0] == 'skills':
            path = Path('skills') / path.parts[1].replace('spotdesk-', 'spotdesk-chat-',1) / Path(*path.parts[2:])
            if path.name == 'SKILL.md':
                data = data.replace(b'spotdesk-',b'spotdesk-chat-')
        chat[path] = data
        put(CHAT/path,data)
    if with_web:
        package[MANIFEST] = studio_names((BENCH/MANIFEST).read_bytes())
        cfg = json.loads(package[MANIFEST])
        recs = cfg['reconfig']['recommendations']['persistent']
        require(len(recs)==len(skill_names) and {item['action']['target']['name'] for item in recs}==skill_names,
                '推荐入口与技能目录不一致')
        require(len({item['id'] for item in recs})==len(recs), '重复的推荐入口')
        html = cfg['reconfig']['home']['entrypoint']['target']['html']
        require(cfg['schemaVersion']=='1.0' and html['path']=='web/index.html','工作台入口无效')
        web = frontend(folder)
        # The desktop ZIP uploader enforces a separate cap on the entire
        # com.doubao/workbench/ subtree, including its manifest.
        web_bytes = sum(map(len,web.values())) + len(package[MANIFEST])
        require(web_bytes <= 5242880, f'工作台首页及清单 {web_bytes} 字节超过 5 MiB')
        print(f'Workbench resources: {web_bytes:,} / 5,242,880 bytes')
        # This directory is build output only. Refresh even when a file was renamed.
        if (BENCH / WEB).is_dir():
            shutil.rmtree(BENCH / WEB)
        package.update(web)
        for path, data in web.items():
            put(BENCH/path, data)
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
    ap.add_argument('--chat-only',action='store_true')
    ap.add_argument('--web-dir',type=Path,default=ROOT/'native-build')
    args = ap.parse_args()
    wb, plugin = prepare(not args.chat_only, args.web_dir.resolve())
    archive('merchant-plugin',plugin)
    if not args.chat_only:
        archive('merchant-workbench',wb)
