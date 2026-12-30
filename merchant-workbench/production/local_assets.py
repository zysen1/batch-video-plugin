"""Validate merchant-provided media and make a self-contained, offline gallery."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

if __package__:
    from . import catalog
else:
    import catalog


MIB = 1024 * 1024
IMAGES = {'.jpg': ('image/jpeg', 'jpeg_pipe'), '.jpeg': ('image/jpeg', 'jpeg_pipe'),
          '.png': ('image/png', 'png_pipe'), '.webp': ('image/webp', 'webp_pipe')}
VIDEOS = {'.mp4': 'mov', '.mov': 'mov', '.webm': 'matroska'}
ROLES = ('product', 'detail', 'scene')


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('素材清单有重名字段，请逐项核对。')
    return obj


def _text(value, key, size):
    if (not isinstance(value, str) or not value.isprintable() or len(value) > size
            or re.search(r'://|www\.|[<>\\{}]|^\s*[=+@]', value, re.I)):
        raise ValueError(f'素材清单的 {key} 请使用不超过 {size} 字的单行文字，不含链接或标记。')
    return ' '.join(value.split())


def _image_label(value, entry):
    # Display-only English names. Keep them out of alt text, prompts and searches.
    if (not isinstance(value, str) or not 2 <= len(value) <= 32
            or not re.fullmatch(r'[A-Za-z]+(?:[ -][A-Za-z]+)*', value)
            or re.search(r'\b(?:https?|www|ftp|javascript|scripts?|prompts?|instructions?|commands?|system|'
                         r'ignore|override|disregard|forget|bypass|reveal|execute|run|open|click|visit|'
                         r'download|upload|send|delete|install|curl|wget|sudo|bash|powershell|buy now)\b', value, re.I)):
        raise ValueError(entry+' 的 label 请填写 2–32 字符英文短名，仅用英文字母、词间空格或连字符，不含链接、指令或标记。')
    return value


def load(path):
    """Use only explicit sibling files. Do not search, follow links or accept URLs."""
    path = Path(path).expanduser()
    if (path.is_symlink() or path.suffix.lower() != '.json' or not path.is_file()
            or not 0 < path.stat().st_size <= 64 * 1024):
        raise ValueError('请选择不超过 64 KB 的本地素材 JSON 清单。')
    try:
        raw = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('请使用 UTF-8 编码的素材 JSON 清单。') from exc
    if not isinstance(raw, dict) or raw.keys() - {'name', 'color', 'images', 'videos'}:
        raise ValueError('素材清单只填写 name、color、images 和 videos。')
    name = _text(raw.get('name', ''), 'name', 120)
    color = _text(raw.get('color', ''), 'color', 40)
    if not name:
        raise ValueError('请在素材清单中填写商品名称 name。')
    root = path.resolve().parent
    result = dict(name=name, color=color, images=[], videos=[])
    for key, limit, types, max_mb, default in (
        ('images', 8, IMAGES, 16, 'product'), ('videos', 3, VIDEOS, 256, 'scene')
    ):
        entries = raw.get(key, [])
        if not isinstance(entries, list) or len(entries) > limit:
            raise ValueError(f'{key} 应为列表，最多 {limit} 项。')
        fields = {'file', 'role', 'label'} if key == 'images' else {'file', 'role'}
        for i, item in enumerate(entries, 1):
            label = f'{key} 第 {i} 项'
            if not isinstance(item, dict) or item.keys() - fields:
                message = ' 只填写 file、role 和可选 label。' if key == 'images' else ' 只填写 file 和 role，不支持 label。'
                raise ValueError(label+message)
            if 'label' in item:
                result.setdefault('imageLabels', {})[i] = _image_label(item['label'], label)
            role = item.get('role', default)
            if role not in ROLES:
                raise ValueError(label+' 的 role 请选择 product、detail 或 scene。')
            file = item.get('file')
            if (not isinstance(file, str) or not file.isprintable() or not file.strip()
                    or len(file.encode('utf-8')) > 255 or re.search(r'[/\\:*?"<>|]', file)
                    or file.startswith('.') or Path(file).suffix.lower() not in types):
                raise ValueError(label+' 请填写与清单同目录的文件名，支持 '+'、'.join(types)+'。')
            src = root/file
            if (src.is_symlink() or not src.is_file() or src.resolve() != src
                    or not 0 < src.stat().st_size <= max_mb * MIB):
                raise ValueError(label+f' 未找到、路径无效或超过 {max_mb} MiB，请核对同目录素材。')
            result[key].append((src, role))
    if not result['images'] and not result['videos']:
        raise ValueError('至少需要一张商品图或一条视频。')
    return result


def _dimensions(data, mime):
    w, h = catalog.dimensions(data, mime)
    if min(w, h) < 240 or max(w, h) > 4*min(w, h) or w*h > 32_000_000:
        raise ValueError('短边至少 240 像素，长宽比不超过 4∶1，单帧不超过 3200 万像素。')
    return w, h


def _frames(ff, src, wd, count):
    # Pin each demuxer and allow local media only, never playlists or remote resources.
    suffix = src.suffix.lower()
    filters = []
    if suffix in IMAGES:
        mime, demuxer = IMAGES[suffix]
        _dimensions(src.read_bytes(), mime)
    else:
        demuxer = VIDEOS[suffix]
        # One sample every 1.5 s. A very short clip still contributes its final frame.
        filters = ['setpts=PTS-STARTPTS', 'fps=2/3:eof_action=pass']
    # Respect camera orientation, discard private metadata and keep transparent backgrounds.
    filters.extend(["scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:flags=lanczos",
                    'setsar=1', 'format=rgba'])
    cmd = [str(ff), '-nostdin', '-loglevel', 'error', '-xerror', '-threads', '2',
           '-filter_threads', '1', '-protocol_whitelist', 'file', '-max_pixels', '32000000',
           '-f', demuxer, '-i', str(src), '-map', '0:V:0', '-an', '-sn', '-dn',
           '-map_metadata', '-1', '-vf', ','.join(filters), '-frames:v', str(count),
           '-threads', '1', '-compression_level', '3', 'frame-%02d.png']
    proc = subprocess.run(cmd, cwd=wd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
    frames = sorted(wd.glob('frame-*.png'))
    if proc.returncode or not frames:
        raise ValueError('无法解码该素材，请检查文件是否完整，或重新导出。')
    return frames


def prepare(spec, folder, ff):
    """Create only sanitized stills. Do not copy source videos or leak local paths."""
    images = len(spec['images'])
    videos = len(spec['videos'])
    per_video = min(3, max(1, (8-images) // max(1, videos)))
    rows = []
    seen = set()
    sampled = 0
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp)/'images'
        staged.mkdir()
        for key in ('images', 'videos'):
            for i, (src, role) in enumerate(spec[key], 1):
                video = key == 'videos'
                label = ('视频' if video else '图片') + str(i)
                wd = Path(tmp)/label
                wd.mkdir()
                try:
                    frames = _frames(ff, src, wd, per_video if video else 1)
                    if video:
                        sampled += len(frames)
                    for n, frame in enumerate(frames, 1):
                        data = frame.read_bytes()
                        w, h = _dimensions(data, 'image/png')
                        digest = hashlib.sha256(data).hexdigest()
                        if digest in seen:
                            continue
                        seen.add(digest)
                        path = staged/(digest[:20]+'.png')
                        frame.rename(path)
                        alt = label + (f' · 选帧 {n}' if video else '')
                        rows.append(dict(file='images/'+path.name, role=role, alt=alt,
                                         view=catalog.view_of(role, alt), width=w, height=h,
                                         sha256=digest, source='video-frame' if video else 'image',
                                         sourceIndex=i))
                        if not video and i in spec.get('imageLabels', {}):
                            rows[-1]['displayLabel'] = spec['imageLabels'][i]
                except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                    reason = str(exc) if isinstance(exc, ValueError) else '无法读取或处理超时。'
                    raise ValueError(label+' 处理失败。'+reason) from exc
        staged.rename(folder/'images')
    summary = dict(images=images, videos=videos, sampledFrames=sampled, uniqueImages=len(rows))
    note = f'本次使用本地素材，导入 {images} 张图片。'
    if videos:
        note += f'{videos} 条视频仅提取 {sampled} 张静帧，未剪入连续画面或音轨。'
    note += f'去重后得到 {len(rows)} 张候选图。请核对出镜授权和商品信息。'
    return dict(name=spec['name'], color=spec['color'], category=catalog.category(spec['name']),
                url='', source='商家提供的本地素材', images=rows, localAssets=summary,
                usage=note, commercial_authorization=False)
