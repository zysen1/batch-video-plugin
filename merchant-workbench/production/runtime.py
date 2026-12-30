"""Prepare a private toolchain. Entry points are start.sh and start.ps1.
The download allowlist is part of the installed skill, never taken from a product page.
"""
import concurrent.futures
import contextlib
import hashlib
import json
import os
import platform
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = Path(sys.prefix).resolve().parent
TARGET = ('windows-x64' if sys.platform == 'win32' else
          'macos-arm64' if platform.machine() in ('arm64','aarch64') else 'macos-x64')
SPEC = json.loads((HERE/'components.json').read_text(encoding='utf-8'))[TARGET]

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda:handle.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()

def identity(key):
    return hashlib.sha256(json.dumps(SPEC[key],sort_keys=True).encode()).hexdigest()[:16]

def layer(key):
    return ROOT/(key+'-'+identity(key))

def valid(path, spec):
    return (path.is_file() and not path.is_symlink() and path.stat().st_size==spec['size']
            and sha(path)==spec['sha256'])

def segmented(curl,dest,spec):
    """Retry bounded byte ranges. Only use the assembled file after full hash verification."""
    size=spec['size']
    chunk=12*1024*1024
    indices=list(range(0,size,chunk))
    # Keep any previously downloaded prefix when retrying a large wheel.
    previous=dest.with_suffix('.part')
    if previous.is_file() and not previous.is_symlink():
        with previous.open('rb') as fd:
            for i in indices:
                block=fd.read(chunk)
                if len(block)<min(chunk,size-i):break
                name=dest.with_suffix('.chunk-'+str(i))
                if not name.exists() and not name.is_symlink():
                    with name.open('xb') as out:out.write(block)
        previous.unlink()
    def piece(start):
        length=min(chunk,size-start)
        path=dest.with_suffix('.chunk-'+str(start))
        if path.is_symlink():raise ValueError('下载目录异常')
        if path.is_file() and path.stat().st_size==length:return path
        cmd=[curl,'-qfsSL','--proto','=https','--proto-redir','=https','--connect-timeout','16',
             '--max-time','165','--retry','2','--retry-delay','1','--max-filesize',str(length),
             '--range',str(start)+'-'+str(start+length-1),'-o',str(path),'-w','%{http_code}',spec['url']]
        got=subprocess.run(cmd,stdout=subprocess.PIPE,timeout=380)
        if got.returncode==63 or got.stdout==b'200':
            raise NotImplementedError('当前服务器不支持分段传输')
        if got.returncode or got.stdout!=b'206' or path.stat().st_size!=length:
            raise RuntimeError('下载中断，完成的分段已保留，重试时自动复用。')
        return path
    try:
        partlist=[piece(0)]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for p in pool.map(piece,indices[1:]):
                partlist.append(p)
                print('组件准备进度 '+str(len(partlist)*100//len(indices))+'%',flush=True)
    except NotImplementedError:
        for start in indices:dest.with_suffix('.chunk-'+str(start)).unlink(missing_ok=True)
        return False
    assembled=dest.with_suffix('.merged')
    if assembled.is_symlink():raise ValueError('下载目录异常')
    with assembled.open('wb') as stream:
        for part in partlist:
            with part.open('rb') as fd:shutil.copyfileobj(fd,stream,1024*1024)
    if not valid(assembled,spec):
        assembled.unlink(missing_ok=True)
        for item in partlist:item.unlink(missing_ok=True)
        raise RuntimeError('下载校验失败，未执行。')
    os.replace(assembled,dest)
    for item in partlist:item.unlink(missing_ok=True)
    return True

def fetch(directory,spec):
    u=urlsplit(spec['url'])
    file=u.path.split('/')[-1]
    if (u.scheme!='https' or u.netloc!='files.pythonhosted.org' or u.query or u.fragment or
        not re.fullmatch(r'[\w.-]+\.whl',file) or not re.fullmatch('[0-9a-f]{64}',spec['sha256'])):
        raise ValueError('组件清单格式错误')
    dest=directory/file
    if valid(dest,spec): return dest
    if os.environ.get('SPOTDESK_OFFLINE')=='1':
        raise RuntimeError('离线缓存尚未就绪')
    print('下载并核验 '+file.split('-')[0]+' '+str(round(spec['size']/1e6,1))+' MB',flush=True)
    curl=str(Path(os.environ['SystemRoot'])/'System32'/'curl.exe') if os.name=='nt' else '/usr/bin/curl'
    part=dest.with_suffix('.part')
    if spec['size']>18*1024*1024 and segmented(curl,dest,spec):return dest
    cmd=[curl,'-qfsSL','--proto','=https','--proto-redir','=https','--connect-timeout','18',
         '--max-time','420','--retry','2','--retry-delay','2','--output',str(part)]
    if part.is_file() and not part.is_symlink() and 0<part.stat().st_size<spec['size']:
        r=subprocess.run([*cmd,'--continue-at','-',spec['url']],timeout=480)
        if r.returncode and r.returncode not in (33,36,22): raise RuntimeError('组件下载中断，请稍后重试')
    if not valid(part,spec):
        if part.is_symlink():raise ValueError('组件缓存异常')
        r=subprocess.run([*cmd,spec['url']],timeout=660)
        if r.returncode: raise RuntimeError('网络暂时不可用，下次可继续准备')
    if not valid(part,spec):
        part.unlink(missing_ok=True)
        raise RuntimeError('下载文件校验失败，未执行')
    os.replace(part,dest)
    return dest

@contextlib.contextmanager
def guarded():
    # The OS releases this lock when a process is interrupted.
    lock=ROOT/'prepare.lock'
    if lock.is_symlink():raise ValueError('缓存路径异常')
    with lock.open('a+b') as stream:
        if os.name=='nt':
            import msvcrt
            if not stream.tell():stream.write(b'1');stream.flush()
            for _ in range(240):
                stream.seek(0)
                try:
                    msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
                    break
                except OSError:time.sleep(2)
            else: raise RuntimeError('另一个任务正在准备')
        else:
            import fcntl
            fcntl.flock(stream,fcntl.LOCK_EX)
        yield

def ready(key):
    d=layer(key)
    try:
        marker=json.loads((d/'.verified.json').read_text())
        return (not d.is_symlink() and marker['key']==identity(key) and
                bool(marker['critical']) and all((d/p).is_file() and not (d/p).is_symlink()
                    and (d/p).stat().st_size==size for p,size in marker['critical'].items()))
    except (OSError,ValueError,KeyError,TypeError):return False

def extract_package(wheel,site):
    """Only preverified self-contained library wheels, no setup scripts or system writes."""
    with zipfile.ZipFile(wheel) as archive:
        for item in archive.infolist():
            name=item.filename.rstrip('/')
            parts=name.split('/')
            if (any(p in ('','.','..') for p in parts) or ':' in name or chr(92) in name
                    or (item.external_attr >> 16) & 0o170000 == 0o120000):
                raise ValueError('组件包含异常路径')
            if parts[0].endswith('.data'):
                if len(parts)<3 or parts[1] not in ('purelib','platlib'):continue
                parts=parts[2:]
            if item.is_dir():continue
            dest=site.joinpath(*parts)
            dest.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(item) as source,dest.open('xb') as target:
                shutil.copyfileobj(source,target,1024*512)
            if os.name!='nt' and (item.external_attr >> 16) & 0o111:
                dest.chmod(0o700)

def prepare(key):
    with guarded():
        if ready(key):return 'cached'
        dest=layer(key)
        if dest.is_symlink():raise ValueError('缓存路径异常')
        cache=ROOT/('downloads-'+identity(key))
        if cache.is_symlink():raise ValueError('缓存路径异常')
        cache.mkdir(exist_ok=True)
        if shutil.disk_usage(ROOT).free < (1300 if key=='model' else 240)*10**6:
            raise RuntimeError('本地空间不足，完整制作建议预留 2 GB')
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            files=list(pool.map(lambda row: fetch(cache,row),SPEC[key]))
        with tempfile.TemporaryDirectory(prefix='.building-',dir=ROOT) as temp:
            site=Path(temp)/'libs'
            for n,wheel in enumerate(files,1):
                print(f'正在展开本地组件 {n}/{len(files)}',flush=True)
                extract_package(wheel,site)
            paths=[p for p in site.rglob('*') if p.is_file() and
                   (p.stat().st_size>=1024*1024 or p.name in ['__init__.py','cacert.pem'])]
            if key=='base':
                ff=next((p for p in paths if p.name.startswith('ffmpeg-') and p.parent.name=='binaries'),None)
                if not ff:raise RuntimeError('未找到校验后的编码器')
                ff.chmod(0o700)
                subprocess.run([str(ff),'-version'],stdout=subprocess.DEVNULL,check=True,timeout=120)
            elif not (site/'bpy').is_dir(): raise RuntimeError('模型组件缺失')
            marker={'key':identity(key),'critical':{p.relative_to(site).as_posix():p.stat().st_size for p in paths}}
            (site/'.verified.json').write_text(json.dumps(marker,sort_keys=True))
            if dest.exists():dest.rename(Path(temp)/'invalid')
            site.rename(dest)
            if not ready(key):raise RuntimeError('制作组件不完整')
        for p in files:p.unlink(missing_ok=True)
        return 'downloaded'

def use(key):
    if not ready(key):raise RuntimeError('组件未完成准备')
    sys.path.insert(0,str(layer(key)))

def main():
    if not (ROOT/'.verified').is_file() or not sys.flags.isolated or sys.version_info[:2]!=(3,11):
        sys.exit('请通过随包的 start.sh 或 start.ps1 启动。')
    for name in ('IMAGEIO_FFMPEG_EXE','PYTHONPATH','PYTHONHOME','BLENDER_USER_SCRIPTS','BLENDER_SYSTEM_SCRIPTS'):
        os.environ.pop(name,None)
    sys.path.insert(0,str(HERE))
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    # The two research commands only need the standard library. Never prepare
    # the video encoder or Blender for a contacts list or a case study.
    if sys.argv[1:2]==['--listing']:
        import listing_task
        return listing_task.main(sys.argv[2:])
    if sys.argv[1:2]==['--playbooks']:
        import playbooks
        print(json.dumps(playbooks.main(sys.argv[2:]),ensure_ascii=False))
        return 0
    if sys.argv[1:2]==['--prospects']:
        import prospects
        if ready('base'):
            os.environ['SSL_CERT_FILE']=str(layer('base')/'certifi'/'cacert.pem')
        return prospects.main(sys.argv[2:])
    if sys.argv[1:2]==['--render']:
        use('base');use('model')
        kind=sys.argv[2]
        if kind not in ('shape','garment','headphones','merchant','jetfan'):raise ValueError('未知模型')
        script=HERE/(kind+'.py')
        if not script.is_file():script=HERE.parent/'blender'/script.name
        sys.argv=[str(script),*sys.argv[3:]]
        runpy.run_path(str(script),run_name='__main__')
        return 0
    info={'platform':TARGET,'python':platform.python_version(),'private':True,
          'interpreter':'downloaded' if os.environ.pop('SPOTDESK_FIRST',None)=='1' else 'cached'}
    if any(arg=='--revise' or arg.startswith('--revise=') for arg in sys.argv[1:]):
        # Revisions never call prepare(), discover(), or Blender. A date-only
        # change does not even need a cached copy of FFmpeg.
        import link_campaign
        ff=None
        if ready('base'):
            folder=layer('base')/'imageio_ffmpeg'/'binaries'
            ff=next((str(path) for path in folder.glob('ffmpeg-*')
                     if path.is_file() and not path.is_symlink() and layer('base') in path.resolve().parents),None)
        info.update(encoder='cached' if ff else 'skipped',blender='skipped')
        return link_campaign.main(tools=(ff,None,info))
    if '--url' in sys.argv:
        import catalog
        if sys.argv.index('--url')+1>=len(sys.argv):raise ValueError('需要商品页链接')
        catalog.check_url(sys.argv[sys.argv.index('--url')+1])
    print('准备本地制作工具 · 无需预装 Python、FFmpeg 或 Blender',flush=True)
    info['encoder']=prepare('base')
    use('base')
    os.environ['SSL_CERT_FILE']=str(layer('base')/'certifi'/'cacert.pem')
    ff=next((layer('base')/'imageio_ffmpeg'/'binaries').glob('ffmpeg-*'))
    os.environ['IMAGEIO_FFMPEG_EXE']=str(ff)
    flags=sys.argv[1:]
    preview='--photos-only' in flags
    command=[sys.executable,'-I','-B',str(HERE/'runtime.py'),'--render']
    def ensure():
        if preview:
            info['blender']='skipped'
            return None
        print('准备三维工具 · 首次下载后将自动复用',flush=True)
        try:
            info['blender']=prepare('model')
            print('工具状态', json.dumps(info,ensure_ascii=False),flush=True)
            return command
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as e:
            info['blender']='unavailable'
            info['reason']='三维组件准备失败。请检查网络和剩余空间，重试会复用已校验的下载。'
            print('三维组件未就绪，继续制作实拍版。',str(e)[:160],flush=True)
            return None
    if flags==['--check']:
        assert ensure()
        use('model')
        import bpy
        print('Blender',bpy.app.version_string)
        subprocess.run([str(ff),'-version'],check=True,timeout=25,stdout=subprocess.DEVNULL)
        print('OK',flush=True)
        return 0
    if flags[:1]==['--packaging']:
        if not ensure():return 1
        return subprocess.call([*command,'merchant',*flags[1:]])
    import link_campaign
    return link_campaign.main(tools=(str(ff),ensure,info))

if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
        print('本次未完成。请检查文件及运行环境后重试。',str(e)[:190],file=sys.stderr)
        sys.exit(1)
