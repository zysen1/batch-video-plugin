"""Offline product reel editor. The CLI prints one JSON result for Doubao or MCP."""
import argparse
from array import array
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import unicodedata
import wave

if __package__:
    from .source import checked_path, API, CDN, MAX_IMAGE
else:
    from source import checked_path, API, CDN, MAX_IMAGE

FPS = 30
PHOTOS = {'.png': 'png_pipe', '.jpg': 'jpeg_pipe', '.jpeg': 'jpeg_pipe', '.webp': 'webp_pipe'}
VIDEOS = {'.mp4': 'mov', '.mov': 'mov', '.m4v': 'mov', '.webm': 'matroska'}
AUDIO = {'.mp3': 'mp3', '.m4a': 'mov', '.wav': 'wav', '.aac': 'aac', '.flac': 'flac', '.ogg': 'ogg'}
FORMATS = {**PHOTOS, **VIDEOS, **AUDIO}
PALETTES = [('FEFFFB', 'C2D9DF', '112B3D'), ('FFF7E9', 'EED7B7', '3A2C24'),
            ('FCFDF6', 'C6D9C6', '133931'), ('FCF9F7', 'EDD4CB', '371D26')]


def binary():
    ffmpeg = os.getenv('IMAGEIO_FFMPEG_EXE') or shutil.which('ffmpeg')
    if not ffmpeg:
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
            ffmpeg = get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise ValueError('缺少 FFmpeg。请在当前 Python 环境安装 imageio-ffmpeg，或把 FFmpeg 加入 PATH。')
    return str(Path(ffmpeg).resolve())


def local(value):
    s = str(value)
    if s.startswith(('\\\\', '//')) or '://' in s or re.search(r'[\x00-\x1f]', s):
        raise ValueError('请使用本地文件路径。')
    return Path(value).expanduser().absolute()


def infile(path, *before):
    # Force local demuxers. An m3u8/concat playlist with a misleading extension cannot load other files.
    return ['-protocol_whitelist', 'file', '-f', FORMATS[path.suffix.lower()], *before, '-i', str(path)]


def digest(paths):
    h = hashlib.sha256()
    for item in paths:
        with item.open('rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
    return h.hexdigest()


@dataclass
class Asset:
    path: Path
    kind: str
    score: float
    alpha: bool
    duration: float = 0.
    seek: float = 0.
    count: int = 1


def clean(s):
    return ' '.join(''.join(c for c in s if not unicodedata.category(c).startswith('C')).split())


def unique_paths(folder, suffixes):
    if not folder.is_dir():
        raise ValueError(f'找不到素材目录 {folder.name}')
    return sorted((p for p in folder.iterdir() if p.suffix.lower() in suffixes and
                   not p.name.startswith('.') and not p.is_symlink() and p.is_file()),
                  key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', p.name.lower())])


def split_line(text):
    # Wrap at word/CJK boundaries, then size the two lines as a group.
    units = re.findall(r"[^\W_]+|[^\w\s]|_|\s", text, flags=re.ASCII)
    def width(s):
        return sum(1.01 if unicodedata.east_asian_width(c) in 'WF' or c in 'MW@%' else
                   .32 if c in ' .iljrtI!:/,' else .69 for c in s)
    if width(text) < 12 or len(units) < 2:
        return [text], width(text)
    split = min(range(1, len(units)), key=lambda i: abs(width(''.join(units[:i])) - width(text) / 2))
    lines = [''.join(u).strip() for u in (units[:split], units[split:])]
    return lines, max(map(width, lines))


def timestamp(frame):
    ms = round(frame * 1000 / FPS)
    return f'00:{ms//60000:02}:{ms//1000%60:02},{ms%1000:03}'


def soundtrack(path, seconds, bars):
    """An original plucked keyboard cue, aligned to the cut points. No sample downloads."""
    rate = 24000
    notes = [(38, 57, 64, 66, 69), (35, 54, 61, 62, 66), (31, 55, 59, 62, 69), (33, 52, 59, 61, 64)]
    beat = seconds / bars / 8
    samples = array('f', [0]) * (rate * seconds)
    for bar in range(bars):
        chord = notes[bar % 4]
        for tick, note, gain in [(0,0,.22), (0,1,.09), (.25,2,.08), (.5,3,.088),
                                 (2.5,4,.08), (4,0,.14), (5,2,.07), (6,3,.055)]:
            start = int(rate * (bar * 8 + tick) * beat)
            omega = 2 * math.pi * 440 * 2 ** ((chord[note] - 69) / 12) / rate
            for i in range(min(len(samples) - start, int(rate * min(1.65, 4 * beat)))):
                a = gain * min(1., i/320) * math.exp(-i/(rate*beat*1.1))
                samples[start+i] += a * (math.sin(omega*i) + .17*math.sin(omega*2.002*i))
    pcm = array('h', (round(v * 30000) for v in samples))
    if sys.byteorder == 'big':
        pcm.byteswap()
    with wave.open(str(path), 'wb') as out:
        out.setparams((1, 2, rate, 0, 'NONE', 'NONE'))
        out.writeframes(pcm.tobytes())


class Editor:
    def __init__(self, args, tmp):
        self.args, self.tmp, self.ff = args, tmp, binary()
        self.w, self.h = {'9:16': (args.size, round(args.size*8/9)*2), '1:1': (args.size, args.size),
                          '16:9': (round(args.size*8/9)*2, args.size)}[args.ratio]
        self.warnings = []
        self.backgrounds = []
        self.traces = {}
        features = self.run(['-filters'])[0]
        if b'drawtext' not in features or b'xfade' not in features:
            raise ValueError('请使用支持 drawtext 和 xfade 的 FFmpeg 完整版。')
        self.fonts()

    def run(self, args, timeout=360, verbose=False):
        cmd = [self.ff, '-nostdin', '-hide_banner', '-y', '-filter_complex_threads', '3',
               '-loglevel', 'info' if verbose else 'error', *args]
        result = subprocess.run(cmd, cwd=self.tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout)
        err = result.stderr.decode('utf8', 'replace')
        if result.returncode:
            raise ValueError('FFmpeg 处理失败。' + err[-420:])
        return result.stdout, err

    def fonts(self):
        paths = ['/System/Library/Fonts/Supplemental/Arial Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']
        if any(ord(c) > 255 for c in self.args.name + ''.join(self.args.line)):
            paths = ['/System/Library/Fonts/Hiragino Sans GB.ttc', 'C:/Windows/Fonts/msyhbd.ttc',
                     '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
                     '/System/Library/Fonts/Supplemental/Arial Unicode.ttf']
        font = self.args.font or next((Path(p) for p in paths if Path(p).is_file()), None)
        if not font or not font.is_file():
            raise ValueError('请通过 --font 指定包含所需文字的 TTF、TTC 或 OTF 字体。')
        shutil.copyfile(font, self.tmp/'title.ttf')

    def probe(self, path):
        photo = path.suffix.lower() in PHOTOS
        def sample(at=0):
            return self.run([*infile(path, *(['-ss', f'{at:.4f}'] if at else [])), '-an',
                             '-frames:v', '1', '-vf', 'scale=56:56,format=rgba', '-f', 'rawvideo', '-'],
                            timeout=25, verbose=True)
        first, info = sample()
        length = 0.
        if not photo:
            m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', info)
            if not m:
                raise ValueError('无法确认时长')
            length = int(m[1])*3600 + int(m[2])*60 + float(m[3])
            if length < .2:
                raise ValueError('视频不足 0.2 秒')
        def inspect(buf, at):
            if len(buf) != 56*56*4:
                return None
            visible = [(buf[i]*3+buf[i+1]*6+buf[i+2])/10 for i in range(0,len(buf),4) if buf[i+3] > 128]
            if len(visible) < 12 or max(visible) - min(visible) < 3:
                return None
            score = min(statistics.pstdev(visible), 65) - abs(statistics.mean(visible) - 137)*.18
            return Asset(path, 'photo' if photo else 'video', score, buf[3::4].count(0) > 30, length, at)
        views = [inspect(first, 0)]
        if length > .6:
            for at in (.42*length, .78*length):
                views.append(inspect(sample(at)[0], at))
        valid = [v for v in views if v]
        if not valid:
            raise ValueError('画面为空或接近纯色')
        return max(valid, key=lambda v: v.score)

    def collect(self):
        args = self.args
        if (args.input/'sources.json').is_file():
            raise ValueError('找到的是网上配景，请把自己的商品图片或视频目录传给 --input。')
        inputs = unique_paths(args.input, PHOTOS.keys() | VIDEOS.keys())
        if len(inputs) > 100:
            raise ValueError('商品目录超过 100 个文件，请先按单品分组。')
        seen = set()
        clips = []
        for path in inputs:
            if path.stat().st_size > (48 if path.suffix.lower() in PHOTOS else 2048)*1024**2:
                self.warnings.append(f'{path.name} 过大，已跳过')
                continue
            h = digest([path])
            if h in seen:
                self.warnings.append(f'{path.name} 与另一份素材相同，已去重')
                continue
            seen.add(h)
            try:
                clip = self.probe(path)
            except (ValueError, subprocess.TimeoutExpired):
                self.warnings.append(f'{path.name} 空白、过短或解码失败，已跳过')
                continue
            self.traces[path] = h
            clips.append(clip)
        clips.sort(key=lambda c: (c.path.stem.lower() in ('front', 'hero', '正面', '主图'), c.score), reverse=True)
        videos = [c for c in clips if c.kind=='video']
        if videos and videos[0] != clips[0]:
            clips.remove(videos[0])
            clips.insert(1, videos[0])
        frames = args.frames or args.input/'frames'
        if args.frames or (frames.is_dir() and not frames.is_symlink()):
            files = unique_paths(frames, {'.png'})
            if not 2 <= len(files) <= 360:
                raise ValueError('旋转帧请提供 2–360 张依次编号的 PNG 图片。')
            sizes = set()
            for i, path in enumerate(files):
                with path.open('rb') as stream:
                    head = stream.read(24)
                if not head.startswith(b'\x89PNG\r\n\x1a\n') or path.stat().st_size > 48*1024**2:
                    raise ValueError(f'旋转序列的 {path.name} 格式或大小无效。')
                sizes.add(head[16:24])
                shutil.copyfile(path, self.tmp/f'frame{i:04}.png')
            if len(sizes) != 1:
                raise ValueError('请使用相同尺寸的旋转帧。')
            seq = self.probe(files[0])
            seq.kind, seq.count = 'rotation', len(files)
            self.traces[seq.path] = digest(files)
            clips.insert(1, seq)
        if not clips:
            raise ValueError('请提供一张可识别的商品图、一段实拍视频或 Blender 旋转帧。')
        if args.background:
            self.load_backgrounds()
        return clips

    def load_backgrounds(self):
        folder = self.args.background
        receipt = folder/'sources.json'
        if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > 512*1024:
            raise ValueError('仅接受 source.py 下载并经你核对的配景目录。')
        records = json.loads(receipt.read_text(encoding='utf8'))
        selected = set(self.args.scene)
        for item in records['images']:
            if selected and item['file'] not in selected:
                continue
            if not re.fullmatch(r'scene-\d{2}\.jpg', item['file']) or item['license'] not in ('CC0', 'Public domain'):
                raise ValueError('配景缺少有效来源。')
            checked_path(item['url'],CDN)
            checked_path(item['page'],API)
            path = folder/item['file']
            if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_IMAGE or digest([path]) != item['sha256']:
                raise ValueError('配景已变更，请重新核对来源。')
            self.probe(path)
            self.backgrounds.append((path, item))
        if selected - {p.name for p,_ in self.backgrounds}:
            raise ValueError('找不到已选配景，请核对 --scene 后面的图片名。')
        if not self.backgrounds:
            raise ValueError('配景目录为空，请重试搜索，或不指定配景。')


    def segment(self, index, clip, n, line):
        w,h,s = self.w,self.h,self.args.size
        landscape, tall = w > h, w < h
        start = 0.
        if clip.kind == 'rotation':
            args = ['-protocol_whitelist', 'file', '-f', 'image2', '-framerate', f'{FPS*clip.count}/{n}',
                    '-i', 'frame%04d.png']
            source = 'setpts=PTS-STARTPTS'
        elif clip.kind == 'video':
            start = max(0., min(clip.seek - .25*n/FPS, clip.duration - n/FPS))
            args = infile(clip.path, '-ss', f'{start:.4f}')
            source = f'setpts=(PTS-STARTPTS)*{min(2,max(1,n/FPS/clip.duration)):.6f}'
        else:
            args = infile(clip.path)
            source = f'loop=loop={n}:size=1:start=0,setpts=N/({FPS}*TB)'
        bright, tint, ink = PALETTES[index % len(PALETTES)]
        graph = [f'gradients=s={w}x{h}:r={FPS}:c0=0x{bright}:c1=0x{tint}:x0={w//2}:y0={h//3}:'
                 f'x1={w}:y1={h}:type=radial:speed=0:seed=1,format=yuv444p[base]']
        bg = 'base'
        trace = {'kind':clip.kind, 'source':clip.path.name if clip.kind!='rotation' else 'frames',
                 'sha256':self.traces[clip.path], 'seek':round(start,3), 'caption':line}
        if clip.kind=='rotation':
            trace['frames'] = clip.count
        if self.backgrounds:
            path, entry = self.backgrounds[index%len(self.backgrounds)]
            args += infile(path)
            trace['background'] = entry
            graph += [f'[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},'
                      f'format=yuva444p,gblur=sigma={s*.004:.2f},colorchannelmixer=aa=0.32[scene]',
                      '[base][scene]overlay=format=yuv444[set]']
            bg = 'set'
        max_w = int(w * (.57 if landscape else 1.06 if clip.alpha and tall else .94))
        max_h = int(h * (.86 if landscape else .62 if tall else .58))
        fx,fy = (.676, .5) if landscape else (.5, .422 if tall else .426)
        # Fit photos and clips in the product area. Overscan transparent cut-outs only.
        z = f'(0.93+0.07*n/{n})' if index%2==0 else f'(1-0.07*n/{n})'
        if clip.kind != 'photo':
            z = '1'
        graph.append(f'[0:v]{source},fps={FPS},tpad=stop_mode=clone:stop_duration={n/FPS:.4f},'
                     f'trim=end_frame={n},format=rgba,scale=w=trunc({max_w}*{z}/2)*2:h=trunc({max_h}*{z}/2)*2:'
                     f'force_original_aspect_ratio=decrease:eval=frame:flags=lanczos,setsar=1[object]')
        graph.append(f'[{bg}][object]overlay=x={int(w*fx)}-w/2:y={int(h*fy)}-h/2:'
                     f'format=yuv444,trim=end_frame={n},setsar=1[visual]')
        texts = []
        def textfile(name, title, size, x, y):
            (self.tmp/name).write_text(title, encoding='utf8')
            texts.append(f'drawtext=textfile={name}:fontfile=title.ttf:expansion=none:fontsize={size}:'
                         f'fontcolor=0x{ink}:x={x}:y={y}:fix_bounds=true')
        x = int(w*.066)
        brand = self.args.name
        fontsize = min(s*.052, w*(.31 if landscape else .76)/max(split_line(brand)[1]*2,1))
        textfile('brand.txt', brand, max(10, round(fontsize)), x, int(h*.073))
        texts.append(f'drawbox=x={x}:y={round(h*.058)}:w={int(.047*w)}:h={max(2, int(.005*s))}:'
                     'color=0xD85632:t=fill')
        if line:
            lines, columns = split_line(line)
            limit = (.332 if landscape else .82)*w
            fontsize = int(min(s*(.092 if tall else .077), limit/max(columns,1)))
            if fontsize < s*.030:
                raise ValueError(f'字幕太长，请拆为两条再试。{line}')
            base = h*(.52 if landscape else .79 if tall else .827)
            for j, title in enumerate(lines):
                top = int(base - .5*fontsize + (j-(len(lines)-1)*.5)*1.15*fontsize)
                textfile(f'line{j}.txt',title,fontsize,x,top)
        graph.append('[visual]' + ','.join(texts) +
                     ',scale=out_range=tv:out_color_matrix=bt709,format=yuv420p,'
                     'setparams=range=tv:colorspace=bt709[shot]')
        self.run([*args, '-filter_complex',';'.join(graph),'-map','[shot]','-frames:v',str(n),
                  '-an','-c:v','libx264','-preset','veryfast','-crf','15','-threads','3', f'{index}.mp4'])
        return trace

    def mix(self, count, cuts, fade, video):
        args, graph = [], []
        for i in range(count):
            args += ['-i', f'{i}.mp4']
            graph.append(f'[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[v{i}]')
        last = 'v0'
        for i in range(1,count):
            graph.append(f'[{last}][v{i}]xfade=transition=fade:duration={fade/FPS:.6f}:'
                         f'offset={(cuts[i]-fade/2)/FPS:.6f}[mix{i}]')
            last = f'mix{i}'
        duration = self.args.seconds
        graph.append(f'[{last}]tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={duration*FPS},format=yuv420p[vid]')
        if self.args.music:
            args += infile(self.args.music, '-stream_loop','-1')
        else:
            soundtrack(self.tmp/'cue.wav', duration, count)
            args += ['-i','cue.wav']
        gain = (.18 if self.args.audio else .75) if self.args.music else (.6 if self.args.audio else 2.8)
        graph.append(f'[{count}:a]aresample=48000,atrim=duration={duration},asetpts=PTS-STARTPTS,volume={gain}[bed]')
        if self.args.audio:
            args += infile(self.args.audio)
            graph += [f'[{count+1}:a]aresample=48000,atrim=duration={duration},asetpts=PTS-STARTPTS[speech]',
                      '[bed][speech]amix=inputs=2:duration=first:normalize=0[combined]']
        track = 'combined' if self.args.audio else 'bed'
        graph.append(f'[{track}]afade=t=in:d=0.08,afade=t=out:st={duration-.55}:d=0.55,'
                     'alimiter=limit=0.93:level=false:latency=true[aud]')
        self.run([*args,'-filter_complex',';'.join(graph),'-map','[vid]','-map','[aud]',
                  '-map_metadata','-1','-t',str(duration),'-c:v','libx264','-threads','4',
                  '-pix_fmt','yuv420p','-colorspace','bt709','-color_range','tv',
                  '-preset','fast','-crf','18','-movflags','+faststart','-c:a','aac',
                  '-ar','48000','-ac','2','-b:a','160k',str(video)],timeout=600)

    def export(self, out):
        clips = self.collect()
        a = self.args
        captions = a.line or [a.name]
        count = max(len(captions), min(6, max(2, round(a.seconds/3))))
        if len(clips)==1 and clips[0].kind=='photo':
            self.warnings.append('只有一张商品图，本次使用推拉镜头。补拍侧面或加旋转帧可丰富画面。')
        cuts = [round(i * a.seconds * FPS / count) for i in range(count+1)]
        fade = 6
        copy_at = {round(i*(count-1)/max(len(captions)-1,1)):t for i,t in enumerate(captions)}
        trace, srt = [], []
        for i in range(count):
            source = clips[i%len(clips)]
            title = copy_at.get(i,'')
            n = cuts[i+1] - cuts[i] + (i>0)*3 + (i<count-1)*3
            row = self.segment(i,source,n,title)
            row.update(start_frame=cuts[i],end_frame=cuts[i+1])
            trace.append(row)
            if title:
                srt.append(f'{len(srt)+1}\n{timestamp(cuts[i])} --> {timestamp(cuts[i+1])}\n{title}\n\n')
        video = out/'video.mp4'
        self.mix(count,cuts,fade,video)
        _, meta = self.run(['-xerror','-i',str(video),'-progress','pipe:2','-f','null','-'],verbose=True)
        frames = re.findall(r'^frame=(\d+)\s*$',meta,re.M)
        if not frames or int(frames[-1])!=FPS*a.seconds or 'Video: h264' not in meta or 'Audio: aac' not in meta:
            raise ValueError('成片复核未通过，请更换损坏素材后重试。')
        self.run(['-ss','0.35','-i',str(video),'-frames:v','1','-q:v','2',str(out/'cover.jpg')])
        picks = '+'.join(f'eq(n\\,{(cuts[i]+cuts[i+1])//2})' for i in range(count))
        self.run(['-i',str(video),'-vf',f'select={picks},scale=360:-2,tile={count}x1:padding=4:color=white',
                  '-frames:v','1','-q:v','2',str(out/'review.jpg')])
        (out/'captions.srt').write_text(''.join(srt),encoding='utf-8')
        manifest = {'product':a.name, 'duration':a.seconds, 'width':self.w, 'height':self.h,
                    'fps':FPS,'frames':int(frames[-1]), 'transition_frames':fade,
                    'music':a.music.name if a.music else 'local-synth','voice':a.audio.name if a.audio else None,
                    'shots':trace, 'warnings':self.warnings,'sha256':digest([video])}
        (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description='把本地商品图、视频和 Blender 渲染结果剪成短片。')
    parser.add_argument('--input',type=local,required=True,help='单品素材目录')
    parser.add_argument('--name',type=clean,required=True,help='商品或品牌名')
    parser.add_argument('--line',type=clean,action='append',default=[],help='一句字幕，可重复传入')
    parser.add_argument('--out',type=local,required=True,help='新的输出目录')
    parser.add_argument('--frames',type=local,help='旋转帧目录，默认读取素材目录下的 frames')
    parser.add_argument('--background',type=local,help='已核对的配景目录')
    parser.add_argument('--scene',action='append',default=[],help='仅选用指定配景文件名，可重复')
    parser.add_argument('--music',type=local,help='配乐文件')
    parser.add_argument('--audio',type=local,help='旁白文件')
    parser.add_argument('--font',type=local,help='自选字体')
    parser.add_argument('--seconds',type=int,default=15,help='成片秒数，范围 4–60')
    parser.add_argument('--ratio',choices=['9:16','1:1','16:9'],default='9:16')
    parser.add_argument('--size',type=int,default=1080,help='短边像素数，范围 320–1440')
    a = parser.parse_args(argv)
    if a.scene and not a.background:
        raise ValueError('请同时指定 --background 配景目录。')
    if not 4 <= a.seconds <= 60 or not 320 <= a.size <= 1440 or a.size%2:
        raise ValueError('请使用 4–60 秒，短边为 320–1440 内的偶数。')
    if not 1 <= len(a.name) <= 32 or len(a.line)>min(8,a.seconds//2) or any(not 1<=len(t)<=60 for t in a.line):
        raise ValueError('商品名请用 1–32 个字。字幕每句 1–60 个字，每句至少留 2 秒，最多 8 句。')
    for p in [a.music,a.audio]:
        if p and (not p.is_file() or p.suffix.lower() not in AUDIO):
            raise ValueError('请指定有效的本地音频文件。')
    if a.out.exists():
        raise ValueError('目标目录已存在，请换一个新目录以保留已有成片。')
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as temp:
        tmp = Path(temp)
        out = tmp/'deliver'
        out.mkdir()
        result = Editor(a,tmp).export(out)
        a.out.mkdir()
        for path in out.iterdir():
            path.replace(a.out/path.name)
    return {'ok':True, 'directory':str(a.out), 'video':str(a.out/'video.mp4'),
            'seconds':a.seconds,'shots':len(result['shots']),'warnings':result['warnings']}


if __name__=='__main__':
    try:
        print(json.dumps(main(),ensure_ascii=False))
    except (ValueError, OSError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        print(json.dumps({'ok':False, 'error':str(e)},ensure_ascii=False),file=sys.stderr)
        sys.exit(1)

