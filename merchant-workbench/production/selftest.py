"""Offline regression suite. Uses a temporary directory, without any network calls."""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import cut, source
else:
    import cut
    import source


def ff(*args):
    subprocess.run([cut.binary(),'-nostdin','-loglevel','error','-y',*map(str,args)],
                   check=True, timeout=40)


class PublicSource(unittest.TestCase):
    def test_queries(self):
        self.assertEqual(source.query_text(' mountain   lake '),'mountain lake')
        for value in ['http://127.0.0.1','secret key','token','a@b.com','C:/photo','file:///tmp']:
            with self.assertRaises(ValueError):
                source.query_text(value)

    def test_public_dns_only(self):
        for ip in ['127.0.0.1','::1','10.2.3.4','169.254.169.254','224.0.0.1','::ffff:127.0.0.1']:
            with patch.object(socket,'getaddrinfo',return_value=[
                    (socket.AF_INET,socket.SOCK_STREAM,0,'',(ip,443))]), self.assertRaises(ValueError):
                source.public_address(source.API)
        with self.assertRaises(ValueError):
            source.public_address('other.example')

    def test_asset_hosts(self):
        for url in ['http://upload.wikimedia.org/a.jpg','https://upload.wikimedia.org.evil.example/a.jpg',
                    'file:/etc/hosts','https://upload.wikimedia.org@127.0.0.1/a.jpg',
                    'https://upload.wikimedia.org/wikipedia/commons/a/ab/%2Ffoo.jpg',
                    'https://upload.wikimedia.org/wikipedia/commons/a/ab/foo.html']:
            with self.assertRaises(ValueError):
                source.checked_path(url,source.CDN)

    def test_license(self):
        meta = {k:{'value':v} for k,v in {'License':'pd','LicenseShortName':'Public domain',
                'Copyrighted':'False','Restrictions':''}.items()}
        info = {'url':'https://upload.wikimedia.org/wikipedia/commons/a/ab/Forest.jpg',
                'descriptionurl':'https://commons.wikimedia.org/wiki/File:Forest.jpg',
                'size':1024, 'width':1200, 'height':800, 'mime':'image/jpeg', 'extmetadata':meta}
        page = {'imageinfo':[info], 'title':'File:Forest.jpg'}
        self.assertEqual(source.candidate(page)['license'],'Public domain')
        for field, value in [('License','cc-by'),('License','unknown'),('Restrictions','personality'),
                             ('LicenseShortName','CC0'),('Copyrighted','True')]:
            with patch.dict(meta, {field:{'value':value}}):
                self.assertIsNone(source.candidate(page))
        meta.update(License={'value':'cc-zero'},LicenseShortName={'value':'CC0'})
        self.assertIsNone(source.candidate(page))
        meta['LicenseUrl']={'value':'https://creativecommons.org/publicdomain/zero/1.0/'}
        self.assertEqual(source.candidate(page)['license'],'CC0')

    def test_bad_image(self):
        for content in [b'<html>',b'',b'\xff\xd8\xff\x00\x00\xff\xd9']:
            with self.assertRaises(ValueError):
                source.jpeg_size(content)


class Editor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.product = cls.root/'商品素材'
        cls.product.mkdir()
        ff('-f','lavfi','-i','testsrc=size=210x210:rate=8','-frames:v','1',cls.product/'front.png')
        cls.base = ['--input',str(cls.product),'--name','NOVA','--size','360','--seconds','4']

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def render(self, name, *options):
        out = self.root/name
        result = cut.main(self.base + ['--out',str(out),*map(str,options)])
        self.assertTrue(result['ok'])
        for fname in ['video.mp4','review.jpg','cover.jpg','captions.srt','manifest.json']:
            self.assertTrue((out/fname).stat().st_size>0)
        manifest = json.loads((out/'manifest.json').read_text(encoding='utf8'))
        self.assertEqual(manifest['sha256'],cut.digest([out/'video.mp4']))
        self.assertEqual(manifest['frames'],manifest['duration']*cut.FPS)
        return manifest

    def test_01_still(self):
        result = self.render('photo','--line',"Don't miss 100% [test]: %{n}")
        self.assertEqual((result['width'],result['height']),(360,640))
        self.assertEqual(result['music'],'burst.mp3' if cut.bundled_music() else None)
        self.assertIn('%{n}',(self.root/'photo'/'captions.srt').read_text(encoding='utf8'))

    def test_02_mixed(self):
        folder = self.root/'mixed'
        shutil.copytree(self.product,folder)
        shutil.copyfile(folder/'front.png',folder/'second.png')
        (folder/'fake.jpg').write_bytes(b'#EXTM3U\nfile:/nonexistent\n')
        ff('-f','lavfi','-i','testsrc2=size=240x180:rate=8','-t','1','-c:v','libx264',folder/'clip.mp4')
        frames = folder/'frames'
        frames.mkdir()
        ff('-f','lavfi','-i','testsrc=size=160x160:rate=6','-frames:v','12',frames/'%04d.png')
        out = self.render('mixed-out','--input',folder,'--ratio','1:1','--seconds','9')
        self.assertEqual((out['width'],out['height']),(360,360))
        self.assertCountEqual([r['kind'] for r in out['shots']],['photo','rotation','video'])
        self.assertEqual(len(out['warnings']),2)

    def test_03_background(self):
        folder = self.root/'gallery'
        folder.mkdir()
        image = folder/'scene-01.jpg'
        ff('-f','lavfi','-i','testsrc2=size=900x720:rate=6','-frames:v','1',image)
        trace = {'images':[{'file':image.name,'license':'Public domain','sha256':cut.digest([image]),
                 'page':'https://commons.wikimedia.org/wiki/File:Forest.jpg',
                 'url':'https://upload.wikimedia.org/wikipedia/commons/a/ab/Forest.jpg'}]}
        (folder/'sources.json').write_text(json.dumps(trace),encoding='utf8')
        out = self.render('background','--background',folder,'--scene',image.name,'--ratio','16:9')
        self.assertEqual((out['width'],out['height']),(640,360))
        self.assertIn('background',out['shots'][0])
        image.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.render('tampered','--background',folder)
        with self.assertRaises(ValueError):
            self.render('download-as-product','--input',folder)

    def test_04_reject(self):
        for args in [['--size','319'],['--seconds','0'],['--scene','scene-01.jpg'],
                     ['--out',str(self.product)],['--frames',str(self.product)],
                     ['--audio','not-a-voice.m3u8']]:
            with self.assertRaises(ValueError):
                cut.main(self.base + ['--out',str(self.root/'invalid'),*args])
        for path in ['http://127.0.0.1/movie','//server/share',r'\\server\share']:
            with self.assertRaises(ValueError):
                cut.local(path)

    def test_05_silent(self):
        with patch.object(cut,'bundled_music',return_value=None):
            result = self.render('silent')
        self.assertIsNone(result['music'])
        self.assertIsNone(result['voice'])
        muted = self.render('muted','--no-music')
        self.assertIsNone(muted['music'])

    def test_06_file_audio(self):
        track = cut.bundled_music()
        if not track:
            self.skipTest('缺少 burst.mp3，跳过本地音乐和旁白文件测试')
        custom = self.root/'custom.mp3'
        shutil.copyfile(track,custom)
        mix = self.render('music','--music',custom,'--audio',track)
        self.assertEqual((mix['music'],mix['voice']),('custom.mp3','burst.mp3'))
        with patch.object(cut,'bundled_music',return_value=None):
            voice = self.render('voice','--audio',custom)
        self.assertEqual((voice['music'],voice['voice']),(None,'custom.mp3'))

    def test_07_packaged_track(self):
        track = cut.bundled_music()
        if not track:
            self.skipTest('缺少 burst.mp3，跳过随包音乐路径测试')
        package = self.root/'scripts'
        package.mkdir()
        with patch.object(cut,'__file__',str(package/'cut.py')):
            self.assertIsNone(cut.bundled_music())
            shutil.copyfile(track,package/'burst.mp3')
            self.assertEqual(cut.bundled_music(),(package/'burst.mp3').resolve())


if __name__=='__main__':
    unittest.main(verbosity=2)

