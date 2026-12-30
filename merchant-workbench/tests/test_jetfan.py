"""Offline concept tests. Set JETFAN_OUTPUT for read-only checks of a rendered project."""
from contextlib import ExitStack
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import zlib

from production import catalog, creatives, link_campaign as studio, motion, reels


BRIEF = dict(method='demo', hook='What would you clean first?', headline='See the details.',
             subline='Explore this handheld concept.', cta='Which angle would you choose?', examples=[])
VIEWS = {'hero': 'product', 'nozzle': 'detail', 'side': 'product', 'rear': 'detail'}
CLIPS = {'youtube': 'YouTube-Shorts.mp4', 'tiktok': 'TikTok.mp4'}
BUNDLE_CLIPS = {**CLIPS, 'youtube': 'YouTube.mp4'}
POSTERS = {'4:5': 'Campaign-4x5.jpg', '9:16': 'Campaign-9x16.jpg'}
PRODUCT_URL = 'https://shop.example.org/products/real-item'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def png(side):
    """Small solid-colour fixture so the real PNG header reader runs without Blender."""
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag+data))
    header = struct.pack('>IIBBBBB', side, side, 8, 6, 0, 0, 0)
    pixels = zlib.compress((b'\0' + b'\x20\x24\x28\xff'*side)*side)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', pixels) + chunk(b'IEND', b'')


class JetFanTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory())).resolve()
        self.out = self.root/'new project'
        self.brief = self.root/'campaign.json'
        self.brief.write_text(json.dumps(BRIEF), encoding='utf-8')
        self.ensure = Mock(return_value=['private-python', '-I', '-B', 'runtime.py', '--render'])
        self.tools = ('local-encoder', self.ensure, {})
        self.args = ['start', '--concept', 'jetfan', '--out', str(self.out)]
        self.discovery = stack.enter_context(patch.object(studio.catalog, 'discover',
                                            side_effect=AssertionError('unexpected product lookup')))
        self.news = stack.enter_context(patch.object(studio.signals, 'collect',
                                       side_effect=AssertionError('unexpected news lookup')))
        self.render = stack.enter_context(patch.object(studio, 'render', side_effect=self.render_fixture))
        stack.enter_context(patch('builtins.print'))

    def render_fixture(self, command, target, log):
        self.assertEqual(command, [*self.ensure.return_value, 'jetfan', '--out', str(target)])
        self.assertEqual(target, self.out/'model')
        self.assertFalse(log.closed)
        (target/'frames').mkdir(parents=True)
        (target/'product.glb').write_bytes(b'glTF mock')
        (target/'product.blend').write_bytes(b'BLENDER mock')
        (target/'recipe.json').write_text('{"template":"jetfan"}', encoding='utf-8')
        frame = png(512)
        for i in range(1, 25):
            (target/'frames'/f'{i:04d}.png').write_bytes(frame)
        for view in VIEWS:
            (target/(view+'.png')).write_bytes(frame)
        # Omit front.png to check the first-frame fallback.
        return 0

    def test_cli_rejects_conflicting_sources_or_unsupported_options(self):
        for extra in [['--url', PRODUCT_URL], ['--revise', 'old'], ['--photos-only'],
                      ['--hook', 'Fresh copy'], ['--cta', 'See more'], ['--channel', 'youtube'],
                      ['--start-date', '2027-06-01']]:
            args = self.args + ['--campaign', str(self.brief), *extra]
            with self.subTest(extra=extra), patch.object(sys, 'argv', args), patch('sys.stderr'):
                with self.assertRaises(SystemExit) as caught:
                    studio.main(self.tools)
                self.assertEqual(caught.exception.code, 2)
        self.ensure.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_direct_entry_rejects_real_product_data_and_missing_or_invalid_brief(self):
        base = dict(url=None, concept='jetfan', campaign=self.brief)
        for change in [dict(url=PRODUCT_URL), dict(images=['https://shop.example.org/real.png']),
                       dict(name='Real model'), dict(color='Blue'), dict(style='cover'),
                       dict(concept='other'), dict(campaign=None), dict(campaign=self.root/'missing.json')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                studio.run(market='US', folder=self.out, tools=self.tools, **{**base, **change})
            self.assertFalse(self.out.exists())
        self.ensure.assert_not_called()
        self.discovery.assert_not_called()
        self.news.assert_not_called()

    def test_failed_product_lookup_never_substitutes_the_concept(self):
        self.discovery.side_effect = ValueError('unavailable')
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            studio.run(PRODUCT_URL, 'US', self.out, self.tools, campaign=self.brief)
        self.render.assert_not_called()
        self.ensure.assert_not_called()
        self.assertFalse((self.out/'product.json').exists())

    def test_missing_model_components_do_not_trigger_a_photo_fallback(self):
        self.ensure.return_value = None
        with self.assertRaisesRegex(ValueError, '三维组件'):
            studio.run(None, 'US', self.out, self.tools, concept='jetfan', campaign=self.brief)
        self.discovery.assert_not_called()
        self.render.assert_not_called()
        self.assertFalse((self.out/'report.json').exists())

    def test_bundle_requests_keyboard_motion_and_requires_a_real_video(self):
        def only_stills(command, target, log):
            self.assertEqual(command[-1], '--keyboard')
            return self.render_fixture(command[:-1], target, log)

        self.render.side_effect = only_stills
        with patch.object(reels, 'compose_landscape') as landscape, patch.object(reels, 'compose') as portrait:
            with self.assertRaisesRegex(ValueError, '使用动画'):
                studio.run(None, 'US', self.out, self.tools, concept='jetfan',
                           campaign=self.brief, bundle=True)
            self.render.assert_called_once()
            landscape.assert_not_called()
            portrait.assert_not_called()
            self.assertFalse((self.out/'report.json').exists())

    def test_render_error_incomplete_turntable_bad_glb_and_small_still_stop_before_edit(self):
        for problem in ['failed', 'missing frame', 'invalid glb', 'tiny image']:
            self.out = self.root/problem

            def broken(command, target, log):
                if problem == 'failed':
                    return 1
                self.render_fixture(command, target, log)
                if problem == 'missing frame':
                    (target/'frames/0024.png').unlink()
                elif problem == 'invalid glb':
                    (target/'product.glb').write_bytes(b'not glTF')
                else:
                    (target/'hero.png').write_bytes(png(96))
                return 0

            self.render.side_effect = broken
            with self.subTest(problem=problem), patch.object(reels, 'compose') as compose:
                with self.assertRaises(ValueError):
                    studio.run(None, 'US', self.out, self.tools, concept='jetfan', campaign=self.brief)
                compose.assert_not_called()
                self.assertFalse((self.out/'report.json').exists())

    def test_mock_launch_keeps_the_concept_local_and_generates_both_deliverables(self):
        def compose(ff, directory, product, youtube, model, trends, *, style, campaign):
            self.assertEqual(ff, self.tools[0])
            self.assertTrue(model and product['concept'])
            self.assertEqual(product['url'], '')
            self.assertEqual(trends['items'], [])
            self.assertIsNone(style)
            self.assertEqual(campaign, BRIEF)
            name = CLIPS['youtube' if youtube else 'tiktok']
            (directory/name).write_bytes(b'mock video')
            return name

        def poster(ff, folder, data, product, assets, ratio, wd):
            (wd/POSTERS[ratio]).write_bytes(b'mock poster')
            return ['images/hero.png']

        argv = self.args + ['--campaign', str(self.brief), '--market', 'GB']
        with patch.object(sys, 'argv', argv), patch.object(reels, 'compose', side_effect=compose) as cuts, \
             patch.object(creatives, '_assets'), patch.object(creatives, '_poster', side_effect=poster):
            self.assertEqual(studio.main(self.tools), 0)
        self.ensure.assert_called_once_with()
        self.render.assert_called_once()
        self.news.assert_not_called()
        self.discovery.assert_not_called()
        self.assertEqual(cuts.call_count, 2)
        self.assertEqual(read(self.out/'report.json')['market'], 'GB')
        self.assertEqual(read(self.out/'campaign.json'), BRIEF)
        self.assert_project(self.out)

    def assert_project(self, out, clips=CLIPS):
        report = read(out/'report.json')
        product = read(out/'product.json')
        self.assertTrue(product['concept'])
        self.assertEqual(product['url'], '')
        self.assertEqual(report['product'], product['name'])
        self.assertEqual(report['modelType'], 'jetfan')
        self.assertTrue(report['model'])
        self.assertIn('非实物拍摄', report['disclosure'])
        self.assertIn('概念', (out/'README.md').read_text(encoding='utf-8'))
        self.assertEqual(report['topicCount'], 0)
        self.assertEqual(read(out/'trends.json')['items'], [])
        self.assertEqual(report['images'], 4)
        self.assertEqual({i['view']: i['role'] for i in product['images']}, VIEWS)
        for row in product['images']:
            self.assertEqual(row['file'], 'images/'+row['view']+'.png')
            body = (out/row['file']).read_bytes()
            self.assertEqual(sha256(body).hexdigest(), row['sha256'])
            self.assertEqual(catalog.dimensions(body, 'image/png'), (row['width'], row['height']))
            self.assertGreaterEqual(row['width'], 480)
            self.assertEqual(row['width'], row['height'])
        self.assertEqual((out/'model/front.png').read_bytes(), (out/'model/frames/0001.png').read_bytes())
        self.assertEqual(report['clips'], clips)
        self.assertEqual(report['posters'], POSTERS)
        self.assertEqual(report['campaign'], 'campaign.json')
        self.assertEqual(set(report['campaignHashes']), {'campaign.json', *POSTERS.values()})
        for name, expected in report['campaignHashes'].items():
            self.assertEqual(sha256((out/name).read_bytes()).hexdigest(), expected)
        if not read(out/'campaign.json')['examples']:
            self.assertIn('测试方向', report['evidence'])
        page = (out/'打开审片.html').read_text(encoding='utf-8')
        self.assertIn('非实物拍摄', page)
        self.assertNotIn('三维外观按图片估计', page)
        self.assertEqual(page.count('非实物拍摄'),1)
        for item in product['images']:
            self.assertIn('src="'+item['file']+'"', page)
        for name in [*clips.values(), *POSTERS.values(), 'model/product.glb', 'model/product.blend']:
            self.assertIn(name, page)
            self.assertTrue((out/name).stat().st_size)

    @unittest.skipUnless(os.getenv('JETFAN_OUTPUT'), 'Set JETFAN_OUTPUT to the rendered concept project')
    def test_rendered_concept_assets_and_campaign(self):
        out = Path(os.environ['JETFAN_OUTPUT']).resolve(strict=True)
        report = read(out/'report.json')
        bundle = report.get('bundle', False)
        clips = BUNDLE_CLIPS if bundle else CLIPS
        self.assert_project(out, clips)
        model = out/'model'
        recipe = read(model/'recipe.json')
        ffmpeg = os.environ.get('IMAGEIO_FFMPEG_EXE')
        if bundle:
            self.assertTrue(recipe['usage']['illustration'])
            self.assertEqual(recipe['usage']['scene'], 'keyboard')
            self.assertEqual(report['motion'], dict(kind='simulation', segments=1, fps=24, frames=144, silent=True))
            self.assertFalse(list(model.glob('usage-*')))
            source, = read(out/'product.json')['motion']
            track = motion.checked(out, source)
            if ffmpeg:
                for path in [model/'usage.mp4', track]:
                    self.assertEqual(motion._scan(ffmpeg, path), (144, 960, 540))
        self.assertEqual(recipe['template'], 'jetfan')
        self.assertTrue(recipe['illustration'])
        self.assertEqual(recipe['unit'], 'relative')
        self.assertEqual((recipe['first_frame'], recipe['frames'], recipe['size']), (1, 24, 512))
        self.assertEqual(recipe['angles'], list(range(0, 360, 15)))
        self.assertEqual(set(recipe['stills']), set(VIEWS))
        self.assertGreater((model/'product.blend').stat().st_size, 10000)
        glb = (model/'product.glb').read_bytes()
        magic, version, total, length, kind = struct.unpack_from('<4sIII4s', glb)
        self.assertEqual((magic, version, total, kind), (b'glTF', 2, len(glb), b'JSON'))
        scene = json.loads(glb[20:20+length])
        self.assertTrue(scene['meshes'] and scene['materials'])
        self.assertFalse(any('uri' in asset for key in ('images', 'buffers') for asset in scene.get(key, [])))
        frames = sorted((model/'frames').glob('*.png'))
        self.assertEqual([path.name for path in frames], [f'{n:04d}.png' for n in range(1, 25)])
        self.assertEqual(len({sha256(path.read_bytes()).digest() for path in frames}), 24)
        for path in frames:
            body = path.read_bytes()
            self.assertEqual(catalog.dimensions(body, 'image/png'), (512, 512))
            self.assertEqual(body[25], 6, 'turntable should have RGBA channels')
        stills = {'images/'+view+'.png' for view in VIEWS}
        self.assertEqual(len({sha256((out/path).read_bytes()).digest() for path in stills}), 4)
        brief = read(out/'campaign.json')
        self.assertEqual(report['method'], brief['method'])
        for ratio, name in POSTERS.items():
            self.assertEqual(catalog.dimensions((out/name).read_bytes(), 'image/jpeg'),
                             (1080, 1350 if ratio == '4:5' else 1920))
            refs = set(report['posterSources'][ratio])
            self.assertTrue(refs and refs <= stills)
        with (out/'7days.csv').open(encoding='utf-8-sig', newline='') as file:
            rows = list(csv.reader(file))[1:]
        self.assertEqual(len(rows), 7)
        durations = {}
        for channel, movie in clips.items():
            path = out/movie
            with path.open('rb') as file:
                self.assertEqual(file.read(8)[4:], b'ftyp')
            self.assertGreater(path.stat().st_size, 10000)
            self.assertGreater((out/(path.stem+'-check.jpg')).stat().st_size, 1000)
            shots = read(out/(path.stem+'-shots.json'))
            if not bundle and brief['method']=='demo':
                self.assertEqual([i['headline'] for i in shots if i['role']=='detail'],
                                 ['The nozzle','The air intake'])
            self.assertEqual(shots[0]['start'], 0)
            self.assertTrue(all(a['end'] == b['start'] for a, b in zip(shots, shots[1:])))
            self.assertEqual((shots[0]['hook'], shots[-1]['cta']), (brief['hook'], brief['cta']))
            self.assertTrue(all(s['method'] == brief['method'] for s in shots))
            sources = {s['source'] for s in shots}
            if bundle:
                self.assertEqual(sources, {source['file']})
                self.assertTrue(all(s['continuous'] and s['sourceFrame']==round(s['start']*24) for s in shots))
                self.assertEqual(shots[-1]['end'], 6)
            else:
                self.assertIn('model/frames/%04d.png', sources)
                self.assertLessEqual(sources, stills | {'model/frames/%04d.png'})
            self.assertTrue(any(row[8] == movie and brief['hook'] in row[9] for row in rows))
            durations[channel] = shots[-1]['end']
            if ffmpeg and bundle:
                size = (1280, 720) if channel=='youtube' else (720, 1280)
                self.assertEqual(motion._scan(ffmpeg, path), (144, *size))
            elif ffmpeg:
                subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-xerror', '-i', str(path),
                                '-map', '0:v:0', '-f', 'null', '-'], check=True, timeout=60)
        if not bundle:
            self.assertLess(durations['tiktok'], durations['youtube'])


if __name__ == '__main__':
    unittest.main()
