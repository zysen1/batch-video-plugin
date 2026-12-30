"""Offline regression tests for the single-file review and seven-day agenda."""
import base64
import csv
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import channels, creatives, review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.out=Path(root.name)
        self.product=dict(name='Field bag',category='backpack',color='Black',images=[])
        self.clips={'youtube':'YouTube-Shorts.mp4','tiktok':'TikTok.mp4'}
        for key,filename in self.clips.items():
            (self.out/filename).write_bytes(key.encode()*50)
        self.info=dict(market='UK',notes=[],model=False,disclosure='Draft',clips=dict(self.clips))
        channels.write(self.out,self.product,{},'UK',self.clips)

    def output(self):
        review.write(self.out,self.product,{},self.info)
        return (self.out/'打开审片.html').read_text(encoding='utf-8')

    def test_index_and_calendar(self):
        page=self.output()
        self.assertEqual(page.count('data:video/mp4;base64,'),2)
        for key in self.clips:
            self.assertIn(base64.b64encode(key.encode()*50).decode(),page)
        self.assertIn('let at=0',page)
        self.assertIn('运营日历.md',(self.out/'README.md').read_text(encoding='utf-8'))
        plan=(self.out/'运营日历.md').read_text(encoding='utf-8')
        for term in ('下一步','Europe/London','48 小时','首条评论','七天表','复盘','平均观看秒数','继续观看比例'):
            self.assertIn(term,plan)
        with (self.out/'7days.csv').open(encoding='utf-8-sig') as f:
            for row in list(csv.reader(f))[1:]:
                self.assertIn('## '+row[0]+'　'+row[5],plan)
                self.assertIn(row[9],plan)

    def test_review_uses_language_from_verified_campaign(self):
        def poster(ff,folder,data,product,assets,ratio,wd):
            (wd/creatives.POSTERS[ratio]).write_bytes(b'jpeg')
            return []
        brief=dict(language='de',method='demo',hook='Staub auf den Tasten?',headline='Die Düse',
                   subline='Eine 3D-Simulation.',cta='Wo fängst du an?')
        with patch.object(creatives,'_assets'),patch.object(creatives,'_poster',side_effect=poster):
            self.info.update(creatives.write(None,self.out,self.product,brief))
        channels.write(self.out,self.product,{},'US',self.clips,campaign=brief)
        page=self.output()
        self.assertIn('aria-label="德语开场"',page)
        self.assertIn('lang="de"',page)
        self.assertIn('Schau genauer hin.',page)
        self.assertIn('Was würdest du',page)
        self.assertNotIn('Take a closer look.',page)
        self.assertIn('Welches Detail',(self.out/'运营日历.md').read_text(encoding='utf8'))

    def test_revision(self):
        calendar=channels.revision_calendar(self.out/'7days.csv','tiktok',hook='Pick a pocket.',first=date(2027,1,8))
        calendar[1][0][12]='已完成'
        channels.write(self.out,self.product,{},'UK',self.clips,calendar=calendar)
        self.info['revision']={'channel':'tiktok'}
        page=self.output()
        self.assertIn('let at=1',page)
        self.assertIn('value="2027-01-08"',page)
        self.assertIn('Pick a pocket.',page)
        plan=(self.out/'运营日历.md').read_text(encoding='utf-8')
        self.assertIn('**下一步**　2027-01-09 · TikTok',plan)
        self.assertIn('## 2027-01-14',plan)
        self.assertIn('Pick a pocket.',plan)

    def test_missing_or_big(self):
        (self.out/self.clips['youtube']).unlink()
        self.assertIn('let at=1',self.output())
        with (self.out/self.clips['youtube']).open('wb') as f:
            f.truncate(review.LIMIT-50)
        with patch('base64.b64encode',side_effect=AssertionError('over budget')):
            page=self.output()
        self.assertNotIn('data:video',page)
        self.assertIn('src="YouTube-Shorts.mp4"',page)
        self.assertLess(len(page),40000)

    def test_untrusted_fields(self):
        self.info['clips']['tiktok']='../not-allowed.mp4'
        self.product['name']='</script><script>alert(1)</script>'
        page=self.output()
        self.assertNotIn('../not-allowed',page)
        self.assertNotIn('<script>alert(1)',page)
        self.assertEqual(page.count('data:video/mp4'),1)
        self.assertNotIn('<script>',(self.out/'运营日历.md').read_text(encoding='utf-8'))


if __name__=='__main__':
    unittest.main()
