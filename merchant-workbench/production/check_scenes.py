"""Offline media checks for a complete four-scene output directory."""
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

if __package__:
    from . import scenes
else:
    import scenes


def inspect(ff, movie):
    if movie.is_symlink() or not movie.is_file() or movie.with_suffix('.jpg').stat().st_size<1000:
        raise ValueError(f'{movie.name} 缺少成片或分镜。')
    video = subprocess.run([ff,'-nostdin','-hide_banner','-xerror','-protocol_whitelist','file','-f','mov',
                            '-i',str(movie),'-an','-vf','scale=72:72,format=gray','-f','rawvideo','-'],
                           check=True,capture_output=True,timeout=40)
    info = video.stderr.decode('utf8','replace')
    if 'Video: h264' not in info or '24 fps' not in info or ('Audio:' in info and 'Audio: aac' not in info):
        raise ValueError(f'{movie.name} 音视频编码或帧率不符。')
    frames = np.frombuffer(video.stdout,dtype=np.uint8).reshape(-1,72,72).astype(np.float32)
    if len(frames)!=144:
        raise ValueError(f'{movie.name} 视频帧数异常。')
    delta = np.abs(np.diff(frames,axis=0)).mean((1,2))
    n = int((delta>.16).sum())
    if n<38 or np.abs(frames[10]-frames[124]).mean()<8 or frames[-1].std()<8:
        raise ValueError(f'{movie.name} 运动或定格检查失败。')
    peak = None
    if 'Audio: aac' in info:
        audio = scenes.run(ff,'-xerror','-protocol_whitelist','file','-f','mov','-i',movie,
                           '-vn','-ar','16000','-ac','1','-f','s16le','-')
        samples = np.frombuffer(audio,dtype='<i2').astype(np.float32)/32768.
        if not 0<len(samples)<=16000*(scenes.DURATION+.1):
            raise ValueError(f'{movie.name} 音轨时长异常。')
        peak = round(float(np.abs(samples).max()),3)
    return {'name': movie.name,'frames':len(frames),'moving':n,'audio_peak':peak,
            'duration':re.search(r'Duration: ([\d:.]+)',info)[1]}


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('请传入含四个视频的目录。')
    path = Path(sys.argv[1]).absolute()
    print(json.dumps([inspect(scenes.executable(),path/(name+'.mp4')) for name in scenes.SCENES]))

