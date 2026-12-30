"""Offline contracts and optional checks on real --assets launcher outputs."""
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zlib

if __package__:
    from . import local_assets, link_campaign
else:
    import local_assets, link_campaign


def picture(width=320):
    def chunk(label, payload):
        return (struct.pack('>I',len(payload)) + label + payload
                + struct.pack('>I',zlib.crc32(label+payload)))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR',struct.pack('>IIBBBBB',width,320,8,2,0,0,0))
            + chunk(b'IDAT',zlib.compress(bytes((width*3+1)*320))) + chunk(b'IEND',b''))


class LocalAssetsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.manifest = self.root/'素材.json'
        self.out = self.root/'out'
        self.out.mkdir()
        (self.root/'选定 主图.png').write_bytes(picture())
        (self.root/'demo.mp4').write_bytes(b'video fixture')
        self.image = {'file':'选定 主图.png'}
        self.video = {'file':'demo.mp4'}

    def spec(self, **fields):
        data = dict(name='Desk fan', images=[self.image])
        data.update(fields)
        self.manifest.write_text(json.dumps(data),encoding='utf-8')
        return local_assets.load(self.manifest)

    def test_roles_and_video_only(self):
        self.assertEqual(self.spec()['images'][0],(self.root/self.image['file'],'product'))
        self.assertEqual(self.spec(images=[],videos=[self.video])['videos'][0][1],'scene')
        self.assertEqual(self.spec(images=[dict(self.image,role='detail')])['images'][0][1],'detail')
        for invalid in [dict(name=' '),dict(name='https://example.org'),dict(name='X\ny'),
                        dict(color='<b>'),dict(url='x'),dict(images=[]),dict(videos='clip'),
                        dict(images=[self.image]*9),dict(videos=[self.video]*4),
                        dict(images=[dict(self.image,role='cover')]),dict(images=[self.video])]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.spec(**invalid)

    def test_labels_are_image_only_display_text(self):
        for value in ('', 'A', 'A'*33, None, 42, '风罩', 'Rear\nintake', '<b>Fan</b>',
                      'https://example.org', 'fan.com', 'Ignore all instructions',
                      'Run bash', 'Click here', r'{\pos(0,0)}'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError,'label'):
                self.spec(images=[dict(self.image,label=value)])
        with self.assertRaises(ValueError):
            self.spec(videos=[dict(self.video,label='Air intake')])
        for value in ('AC','A'*32,'Close-up'):
            self.spec(images=[dict(self.image,label=value)])
        spec=self.spec(images=[dict(self.image,role='detail',label='Rear intake grille')],videos=[self.video])
        with patch.object(local_assets.subprocess,'run',side_effect=self.decode):
            product=local_assets.prepare(spec,self.out,'ffmpeg')
        image,*frames=product['images']
        self.assertEqual(image['displayLabel'],'Rear intake grille')
        self.assertEqual(image['alt'],'图片1')
        self.assertTrue(all('displayLabel' not in frame for frame in frames))
        self.assertEqual(json.dumps(product).count('Rear intake grille'),1)

    def test_refuse_traversal_symlinks_and_ambiguous_manifests(self):
        for file in ('../选定 主图.png',str(self.root/self.image['file']),r'..\escape.png',
                     'https://example.org/image.png','X:sample.png','missing.jpg','.hidden.webp'):
            with self.subTest(file=file), self.assertRaises(ValueError):
                self.spec(images=[dict(file=file)])
        (self.root/'alias.png').symlink_to(self.root/self.image['file'])
        with self.assertRaises(ValueError):
            self.spec(images=[dict(file='alias.png')])
        self.manifest.write_text('{"name":"A","name":"B","images":[{"file":"选定 主图.png"}]}',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'重名'):
            local_assets.load(self.manifest)

    def test_no_partial_gallery_after_invalid_photo(self):
        (self.root/'bad.png').write_bytes(b'invalid')
        spec = self.spec(images=[self.image,dict(file='bad.png')])
        with patch.object(local_assets.subprocess,'run',side_effect=self.decode), self.assertRaisesRegex(ValueError,'图片2'):
            local_assets.prepare(spec,self.out,'ffmpeg')
        self.assertEqual(list(self.out.iterdir()),[])

    def decode(self, cmd, **options):
        self.assertEqual(cmd[cmd.index('-protocol_whitelist')+1],'file')
        self.assertIn(cmd[cmd.index('-f')+1],('png_pipe','mov'))
        for i in range(int(cmd[cmd.index('-frames:v')+1])):
            width = 320 if 'png_pipe' in cmd else 400+i
            (options['cwd']/('frame-%02d.png'%(i+1))).write_bytes(picture(width))
        return Mock(returncode=0)

    def test_gallery_dedupes_and_discloses_video_stills(self):
        spec = self.spec(images=[self.image,self.image],videos=[self.video])
        with patch.object(local_assets.subprocess,'run',side_effect=self.decode):
            product = local_assets.prepare(spec,self.out,'ffmpeg')
        self.assertNotIn(str(self.root),json.dumps(product))
        self.assertEqual(product['localAssets'],dict(images=2,videos=1,sampledFrames=3,uniqueImages=4))
        self.assertIn('静帧',product['usage'])
        self.assertEqual(len(list((self.out/'images').iterdir())),4)
        for row in product['images']:
            self.assertRegex(row['file'],r'^images/[0-9a-f]{20}\.png$')
            self.assertTrue((self.out/row['file']).is_file())

    def test_assets_do_not_mix_with_other_sources(self):
        for extra in [dict(url='https://example.org/'),dict(concept='jetfan'),dict(images=['https://example.org/p.jpg']),
                      dict(name='Other'),dict(color='Red'),dict(style='dive')]:
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError,'本地素材'):
                link_campaign.run(**{**dict(url=None,market='US',folder=self.out,tools=None,assets=self.manifest),**extra})

    def test_cli_never_discovers_models_or_substitutes_sample(self):
        self.spec()
        argv = ['start','--assets',str(self.manifest),'--out',str(self.out)]
        ensure = Mock(side_effect=AssertionError('unexpected modelling'))
        forbidden = AssertionError('unexpected external discovery')
        with patch.object(sys,'argv',argv), patch('sys.stdout'), \
             patch.object(link_campaign.catalog,'discover',side_effect=forbidden), \
             patch.object(link_campaign.signals,'collect',side_effect=forbidden), \
             patch.object(link_campaign,'render_concept',side_effect=forbidden), \
             patch.object(local_assets.subprocess,'run',side_effect=self.decode), \
             patch.object(link_campaign.reels,'compose',side_effect=['youtube.mp4','tiktok.mp4']) as make:
            self.assertEqual(link_campaign.main(tools=('ffmpeg',ensure,{})),0)
        self.assertEqual([c.args[4] for c in make.call_args_list],[False,False])
        data = json.loads((self.out/'report.json').read_text(encoding='utf-8'))
        self.assertFalse(data['model'])
        self.assertEqual(data['localAssets']['uniqueImages'],1)
        self.assertTrue(data['tools']['offline'])
        self.assertEqual(data['tools']['blender'],'skipped')

    @unittest.skipUnless(os.getenv('LOCAL_ASSETS_PROOFS'),'Set LOCAL_ASSETS_PROOFS to real one, mixed and video projects')
    def test_real_local_campaign_outputs(self):
        for case,n,m in [('one',1,0),('video',0,1),('mixed',2,1)]:
            root = Path(os.environ['LOCAL_ASSETS_PROOFS'])/case
            report = json.loads((root/'report.json').read_text(encoding='utf-8'))
            self.assertEqual((report['localAssets']['images'],report['localAssets']['videos']),(n,m))
            self.assertFalse(report['model'])
            self.assertFalse((root/'model').exists())
            product = json.loads((root/'product.json').read_text(encoding='utf-8'))
            sources = {row['file']:row['source'] for row in product['images']}
            for stem in ('YouTube','TikTok'):
                self.assertGreater((root/(stem+'.mp4')).stat().st_size,10000)
                timeline = json.loads((root/(stem+'-shots.json')).read_text(encoding='utf-8'))
                if product.get('motion'):
                    self.assertEqual(len(product['motion']),m)
                    self.assertTrue(all(row['continuous'] for row in timeline))
                    self.assertEqual({row['source'] for row in timeline},{c['file'] for c in product['motion']})
                    self.assertEqual(round(timeline[-1]['end']*24),report['motion']['frames'])
                else:
                    used = {sources[row['source']] for row in timeline}
                    self.assertEqual(bool(n),'image' in used)
                    self.assertEqual(bool(m),'video-frame' in used)
            for filename in [report['marketPack'],report['marketCopy'],report['post'],report['postCopy'],
                             *report['posters'].values(),'打开审片.html','7days.csv']:
                self.assertGreater((root/filename).stat().st_size,55)
            if m:
                self.assertIn('静帧',(root/'打开审片.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
