"""Offline checks for the signed-off private media workflow. Never install software."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest
from unittest import mock
from urllib.parse import urlsplit
from production import runtime,link_campaign

class RuntimeTests(unittest.TestCase):
    def test_lock_includes_only_wheels_and_hashes(self):
        data=json.loads((runtime.HERE/'components.json').read_text())
        self.assertEqual(set(data),{'macos-x64','macos-arm64','windows-x64'})
        for platform,d in data.items():
            self.assertIn('imageio_ffmpeg',str(d['base']))
            self.assertIn('bpy-4.5',str(d['model']))
            self.assertNotIn('bpy-',str(d['base']))
            for row in d['base']+d['model']:
                url=urlsplit(row['url'])
                self.assertEqual(('https','files.pythonhosted.org'),(url.scheme,url.netloc))
                self.assertTrue(url.path.endswith('.whl'))
                self.assertRegex(row['sha256'],r'^[0-9a-f]{64}$')
                self.assertGreater(row['size'],0)

    def test_reject_injected_component_before_network_or_execution(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch('subprocess.run') as run:
            with self.assertRaises(ValueError):
                runtime.fetch(Path(tmp),dict(url='https://example.org/not-a-package.whl',sha256='f'*64,size=12))
            run.assert_not_called()

    def test_tampered_archive_never_promoted(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch('subprocess.run') as run:
            dest=Path(tmp)/'wheel.whl'
            dest.with_suffix('.chunk-0').write_bytes(b'BAD')
            with self.assertRaisesRegex(RuntimeError,'校验'):
                runtime.segmented('curl',dest,dict(sha256=hashlib.sha256(b'abc').hexdigest(),size=3))
            self.assertFalse(dest.exists())
            run.assert_not_called()

    def test_reuses_completed_chunks_without_network(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch('subprocess.run') as run:
            dest=Path(tmp)/'wheel.whl'
            dest.with_suffix('.chunk-0').write_bytes(b'abc')
            self.assertTrue(runtime.segmented('curl',dest,dict(sha256=hashlib.sha256(b'abc').hexdigest(),size=3)))
            run.assert_not_called()
            self.assertEqual(dest.read_bytes(),b'abc')

    def test_cache_recognizes_missing_binary(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(runtime,'ROOT',Path(tmp)):
            path=runtime.layer('model')
            path.mkdir()
            (path/'.verified.json').write_text(json.dumps({'key':runtime.identity('model'),'critical':{'bin':10}}))
            self.assertFalse(runtime.ready('model'))
            (path/'bin').write_bytes(b'x'*10)
            self.assertTrue(runtime.ready('model'))
            with mock.patch('subprocess.run') as run:
                self.assertEqual(runtime.prepare('model'),'cached')
                run.assert_not_called()
            (path/'bin').write_bytes(b'x')
            self.assertFalse(runtime.ready('model'))

    def test_unknown_products_and_inappropriate_angles(self):
        for category,name in [('other','Stone Themed Table Light'),('backpack','Everyday Bag'),('garment','Wool socks'),('headphones','Mini earbuds')]:
            self.assertEqual(link_campaign.shape(dict(name=name,category=category)),'shape')
        self.assertFalse(link_campaign.candidates(dict(images=[{'role':'model'},{'role':'scene'},{'role':'product','alt':'person in studio'}])))
        self.assertEqual(len(link_campaign.candidates(dict(images=[dict(role='product',alt='A grey quilted camera case')]))),1)

    def test_no_global_interpreter_or_developer_cache_in_launcher(self):
        for f in ['start.sh','start.ps1','link_campaign.py','runtime.py']:
            s=(runtime.HERE/f).read_text()
            for forbidden in ['.cache/vela-blender','/usr/bin/python','shutil.which(', 'sudo ', 'ExecutionPolicy Bypass']:
                self.assertNotIn(forbidden,s)


    def test_unpack_wheels_in_a_private_user_folder(self):
        import zipfile
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)
            with zipfile.ZipFile(path/'ok.whl','w') as z:
                z.writestr('lib/ok.txt','hi')
                z.writestr('lib.data/purelib/sub/name','here')
                z.writestr('lib.data/scripts/not-installed','skip')
            runtime.extract_package(path/'ok.whl',path/'private')
            self.assertEqual((path/'private/lib/ok.txt').read_text(),'hi')
            self.assertEqual((path/'private/sub/name').read_text(),'here')
            self.assertFalse(list(path.rglob('not-installed')))
            for name in ['../out.txt','/abs.txt',r'C:\system\file','lib/../../secret']:
                with zipfile.ZipFile(path/'bad.whl','w') as z:z.writestr(name,'skip')
                with self.assertRaises(ValueError):runtime.extract_package(path/'bad.whl',path/'private')
            self.assertFalse((path/'out.txt').exists())

    def test_keep_advancing_render_and_kill_a_stall(self):
        import subprocess,io
        with tempfile.TemporaryDirectory() as d, mock.patch('subprocess.Popen') as popen:
            root=Path(d)
            (root/'frames').mkdir()
            process=popen.return_value.__enter__.return_value
            def step(timeout):
                count=len(list((root/'frames').glob('*.png')))
                if count==3:return 0
                (root/'frames'/f'{count}.png').write_bytes(b'image')
                raise subprocess.TimeoutExpired('test',timeout)
            process.wait.side_effect=step
            process.poll.return_value=0
            with mock.patch('time.monotonic',side_effect=[0,5,10,15]):
                self.assertEqual(link_campaign.render(['test'],root,io.BytesIO(),idle=6,limit=50),0)
            process.kill.assert_not_called()
            process.poll.return_value=None
            process.wait.side_effect=[subprocess.TimeoutExpired('test',1),subprocess.TimeoutExpired('test',1),-9]
            with mock.patch('time.monotonic',side_effect=[0,2,11]),self.assertRaises(subprocess.TimeoutExpired):
                link_campaign.render(['test'],root,io.BytesIO(),idle=6,limit=50)
            process.kill.assert_called_once()

