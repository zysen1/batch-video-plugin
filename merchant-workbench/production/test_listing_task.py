"""Offline integration of text-only listings and local-media campaign handoff."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import creatives, link_campaign, listing_task, local_assets, market_pack, playbooks
else:
    import creatives, link_campaign, listing_task, local_assets, market_pack, playbooks


PRODUCT = {'product': 'Desk fan', 'market': 'US'}
LISTING = dict(title='Angled desk fan', bullets=['Angled base', 'Graphite finish'],
               description='The angled base sits on a desk.', keywords=['desk fan', 'graphite'],
               tiktok='What sits next to your keyboard?', youtube='See the fan from the side.',
               instagram='Which finish would you choose?')


def read(path):
    return path.read_text(encoding='utf-8')


class ListingTaskTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / '资料.json'
        self.out = self.root / '文案'
        # The test fixtures are self-contained. An attempted network operation must fail.
        for target in ('socket.getaddrinfo', 'socket.socket.connect', 'subprocess.Popen'):
            guard = patch(target, side_effect=AssertionError('unexpected network or external tool'))
            guard.start()
            self.addCleanup(guard.stop)

    def args(self, output):
        return ['--input', str(self.source), '--out', str(output)]

    def save(self, payload):
        self.source.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8-sig')

    def text_only(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(listing_task.main(self.args(self.out)), 0)
        self.assertIn(str(self.out / market_pack.PAGE), output.getvalue())
        self.assertEqual({p.name for p in self.out.iterdir()},
                         {market_pack.TEXT, market_pack.PAGE, 'report.json'})
        report = json.loads(read(self.out / 'report.json'))
        self.assertEqual(report['clips'], {})
        self.assertNotIn('.mp4', read(self.out / report['marketPack']))
        return read(self.out / report['marketCopy'])

    def test_text_only_supports_title_with_either_description_or_bullets(self):
        self.save(dict(PRODUCT, listing={'title': LISTING['title'], 'description': LISTING['description']}))
        self.assertIn(LISTING['description'], self.text_only())
        self.out = self.root / '日本'
        self.save(dict(product='卓上ファン', market='JP', listing={'title':'卓上ファン', 'bullets':['傾斜付きの台座']}))
        text = self.text_only()
        self.assertIn('傾斜付きの台座', text)
        self.assertIn('日语待本地化', text)

    def test_size_boundaries_and_preserve_destination(self):
        payload = dict(PRODUCT, product='A'*160, listing=LISTING)
        self.source.write_bytes(json.dumps(payload).encode().ljust(65536))
        text = self.text_only()
        with self.assertRaises((ValueError, FileExistsError)):
            listing_task.main(self.args(self.out))
        self.assertEqual(read(self.out / market_pack.TEXT), text)
        self.out = self.root / 'another'
        self.source.write_bytes(self.source.read_bytes() + b' ')
        with self.assertRaises(ValueError):
            listing_task.main(self.args(self.out))
        self.assertFalse(self.out.exists())

    def test_bad_input_leaves_no_partial_output(self):
        data = dict(PRODUCT, listing=LISTING)
        for payload in [[], dict(data, market='AU'), dict(data, market=[]), dict(data, product=' '),
                        dict(data, product='A'*161), dict(data, product='X\nY'), PRODUCT,
                        dict(data, listing={'title':'Brief'}), dict(data, listing={'bullets':['One']}),
                        dict(data, listing={'title':'Title', 'bullets':['   ']})]:
            self.save(payload)
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                listing_task.main(self.args(self.out))
            self.assertFalse(self.out.exists())
        for raw in (b'', b'{', b'\xff'):
            self.source.write_bytes(raw)
            with self.assertRaises(ValueError):
                listing_task.main(self.args(self.out))
        self.save(data)
        actual = self.source.rename(self.root / 'real.json')
        self.source.symlink_to(actual)
        with self.assertRaises(ValueError):
            listing_task.main(self.args(self.out))
        self.assertFalse(self.out.exists())

    def test_invalid_listing_rejected_at_each_entry(self):
        basic = playbooks.analyze(PRODUCT)['campaign']
        for field in (dict(title='A'*161), dict(bullets=['x']*6), dict(keywords=['=1+1']),
                      dict(instagram='https://example.com/'), dict(unknown=True)):
            bad = {**LISTING, **field}
            self.save(dict(PRODUCT, listing=bad))
            with self.subTest(field=field):
                for command in (listing_task.main, playbooks.main):
                    with self.assertRaises(ValueError):
                        command(self.args(self.out))
                with self.assertRaises(ValueError):
                    creatives.validate(dict(basic, listing=bad))
                with self.assertRaises(ValueError):
                    market_pack.write(self.out, {'name':'Fan'}, {}, dict(basic, listing=bad), 'US')
                self.assertFalse(self.out.exists())

    def test_conflicting_titles_are_not_silently_replaced(self):
        payload = json.dumps(dict(PRODUCT, listing=LISTING))
        payload = payload.replace('"title":', '"title":"First version","title":')
        self.source.write_text(payload, encoding='utf-8')
        for command in (listing_task.main, playbooks.main):
            with self.subTest(command=command), self.assertRaises(ValueError):
                command(self.args(self.out))
        self.assertFalse(self.out.exists())

    def research(self, **extra):
        self.save(dict(PRODUCT, hook='Desk or table?', subline='The base is angled.', **extra))
        folder = self.root / '选题'
        report = playbooks.main(self.args(folder))
        self.assertEqual(report['signals'], 0)
        self.assertTrue((folder / '海外营销案例.html').is_file())
        return folder / 'campaign.json'

    def test_normalization_survives_round_trip_and_downloadable_copy(self):
        raw = dict(LISTING, bullets=LISTING['bullets']+['angled base'], keywords=[' desk fan ', 'Graphite', 'graphite'])
        campaign = self.research(listing=raw)
        brief = creatives.load(campaign)
        self.assertEqual(brief['listing'], dict(LISTING, keywords=['desk fan', 'Graphite']))
        self.assertEqual(brief, json.loads(read(campaign)))
        pack = market_pack.write(self.out, {'name':PRODUCT['product']}, {}, brief, 'US')
        for path in pack.values():
            text = read(self.out / path)
            for phrase in (LISTING['title'], *LISTING['bullets'], 'desk fan, Graphite', LISTING['description'],
                           LISTING['tiktok'], LISTING['youtube'], LISTING['instagram']):
                self.assertIn(phrase, text)

    def local_bundle(self, campaign, fail_poster=False):
        manifest = self.root / '图片清单.json'
        manifest.write_text(json.dumps(dict(name='Desk fan', color='Graphite', images=[{'file':'photo.png'}])))
        (self.root / 'photo.png').write_bytes(b'input photo')

        # Only the codec boundary is simulated. Keep the real manifest, brief, report and HTML pipeline.
        def frames(ff, source, wd, count):
            target = wd / 'still.png'
            target.write_bytes(source.read_bytes())
            return [target]

        def encode(ff, args, wd):
            if fail_poster:
                raise RuntimeError('poster fixture failure')
            Path(args[-1]).write_bytes(b'\xff\xd8\xffjpeg')

        def movie(name):
            (self.out / name).write_bytes(b'clip')
            return name

        with redirect_stdout(StringIO()), patch.object(local_assets, '_frames', side_effect=frames), \
             patch.object(local_assets, '_dimensions', return_value=(400,400)), \
             patch.object(creatives.reels, 'inspect', return_value={'_mode':'studio'}), \
             patch.object(creatives.reels, 'ff', side_effect=encode), \
             patch.object(creatives.reels, 'compose', side_effect=lambda *a,**kw: movie('TikTok.mp4')), \
             patch.object(creatives.reels, 'compose_landscape', side_effect=lambda *a,**kw: movie('YouTube.mp4')):
            ok = link_campaign.run(None, 'US', self.out, ('fixture', None, {}), assets=manifest,
                                   bundle=True, campaign=campaign)
        self.assertEqual(ok, not fail_poster)
        report = json.loads(read(self.out / 'report.json'))
        self.assertTrue(report['tools']['offline'])
        self.assertEqual(report['localAssets']['images'], 1)
        self.assertFalse(report['model'])
        self.assertIn(report['marketPack'], read(self.out / 'README.md'))
        self.assertIn(report['marketPack'], read(self.out / '打开审片.html'))
        if not fail_poster:
            self.assertEqual(creatives.load(self.out / 'campaign.json'), creatives.load(campaign))
        return read(self.out / report['marketCopy'])

    def test_local_images_without_listing_keep_legacy_brief_and_derive_copy(self):
        campaign = self.research()
        self.assertNotIn('listing', creatives.load(campaign))
        words = self.local_bundle(campaign)
        self.assertIn('The base is angled.', words)
        self.assertIn('Color · Graphite', words)

    def test_seller_copy_survives_local_campaign(self):
        words = self.local_bundle(self.research(listing=LISTING))
        self.assertIn(LISTING['title'], words)
        self.assertIn(LISTING['youtube'], words)
        page = read(self.out / market_pack.PAGE)
        for asset in ('TikTok.mp4','YouTube.mp4','Campaign-4x5.jpg','Campaign-9x16.jpg'):
            self.assertIn('href="'+asset+'"', page)

    def test_unavailable_poster_does_not_lose_seller_copy(self):
        words = self.local_bundle(self.research(listing=LISTING), fail_poster=True)
        self.assertIn(LISTING['description'], words)
        self.assertNotIn('Campaign-4x5.jpg', read(self.out / market_pack.PAGE))


if __name__ == '__main__':
    unittest.main()
