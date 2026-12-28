"""Contracts for a campaign that joins a landscape master, a vertical edit and a social draft."""
import csv
import json
import os
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest

from production import channels, creatives, link_campaign, review, revise

BRIEF = dict(method='demo', hook='Keyboard gaps or car vents?', headline='Small gaps. Short nozzle.',
             subline='Our design has a short nozzle.', cta='What should we test first?', examples=[])
PRODUCT = dict(name='Air duster',color='Graphite',market='US',category='other',images=[],concept=True)


class PostReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images=[]
        self.buttons=[]
    def handle_starttag(self, tag, attrs):
        if tag=='img':
            self.images.append(dict(attrs)['src'])
        if tag=='button':
            self.buttons.append(dict(attrs)['id'])


class CampaignBundleTest(unittest.TestCase):
    def test_portable_post_has_both_local_images_and_escapes_dynamic_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)
            for filename in creatives.POSTERS.values():
                (out/filename).write_bytes(b'\xff\xd8\xffinternal')
            raw='Sample </textarea><script>bad()</script>'
            report=creatives.write_post(out,dict(PRODUCT,name=raw),BRIEF,'US')
            page=(out/report['post']).read_text()
            text=(out/report['postCopy']).read_text()
            reader=PostReader()
            reader.feed(page)
            self.assertEqual(len(reader.images),2)
            self.assertTrue(all(x.startswith('data:image/jpeg;base64,') for x in reader.images))
            self.assertEqual(reader.buttons,['copy','save'])
            self.assertNotIn(raw,page)
            self.assertIn('三维概念样机',page)
            for key in ('hook','subline','cta'):
                self.assertIn(BRIEF[key],text)
            with self.assertRaises(ValueError):
                creatives.write_post(out,PRODUCT,BRIEF,'US')

    def test_campaign_cannot_report_a_post_without_both_assets(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)
            with self.assertRaises(ValueError):
                creatives.write_post(out,PRODUCT,BRIEF,'US')
            self.assertFalse((out/'图文帖.html').exists())
            with self.assertRaisesRegex(ValueError,'campaign'):
                link_campaign.run(None,'US',out,None,concept='jetfan',bundle=True)

    def test_wide_calendar_and_review_preserve_channel_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            out=Path(directory)
            channels.write(out,PRODUCT,{'items':[]},'US',revise.BUNDLE,campaign=BRIEF,bundle=True)
            header,rows=channels.revision_calendar(out/'7days.csv','youtube',hook='Edited landscape')
            self.assertEqual(len(rows),7)
            self.assertEqual([row[8] for row in rows if any(row[9:12])],
                             ['TikTok.mp4','YouTube.mp4','图文帖.html'])
            self.assertEqual(rows[1][9],BRIEF['hook'])
            self.assertEqual(rows[2][9],'Edited landscape')
            self.assertNotIn('Shorts',(out/'channels.md').read_text())
            review._calendar(out,dict(name='Air duster'),rows)
            notes=(out/'运营日历.md').read_text()
            self.assertNotIn('YouTube Shorts',notes)
            self.assertIn('YouTube 横屏对照平均观看时长',notes)
            self.assertIn('下周只改一个变量',notes)
            for movie in revise.BUNDLE.values():
                (out/movie).write_bytes(b'video')
            cuts=review._cuts(out,rows,dict(bundle=True,clips=revise.BUNDLE))
            self.assertEqual([(c['channel'],c['wide']) for c in cuts],[('YouTube',True),('TikTok',False)])
            self.assertEqual(cuts[0]['lines'][0],'Edited landscape')

    @unittest.skipUnless(os.getenv('BUNDLE_OUTPUT'),'Set BUNDLE_OUTPUT to the final campaign')
    def test_live_bundle(self):
        out=Path(os.environ['BUNDLE_OUTPUT'])
        report=json.loads((out/'report.json').read_text())
        self.assertTrue(report['bundle'])
        self.assertEqual(report['clips'],revise.BUNDLE)
        self.assertTrue((out/report['post']).stat().st_size>10000)
        self.assertGreater((out/report['postCopy']).stat().st_size,55)
        for filename in report['clips'].values():
            self.assertGreater((out/filename).stat().st_size,10000)
        self.assertFalse((out/'YouTube-Shorts.mp4').exists())
        page=(out/'打开审片.html').read_text()
        for word in ['横屏 YouTube','竖屏 TikTok','图文帖.html','图文帖.txt']:
            self.assertIn(word,page)
        self.assertNotIn('YouTube Shorts', (out/'运营日历.md').read_text())
        with (out/'7days.csv').open(encoding='utf-8-sig') as fd:
            rows=list(csv.reader(fd))
        self.assertEqual(len(rows),8)
        self.assertTrue(all(not row[8] or (out/row[8]).exists() for row in rows[1:]))


if __name__=='__main__':
    unittest.main()
