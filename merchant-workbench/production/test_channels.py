"""Offline checks for copy, source attribution and empty metric cells."""
import csv
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from .channels import revision_calendar, write
else:
    from channels import revision_calendar, write


class ChannelsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / '商品'
        self.prod = dict(name='Fairbuds XL Headphones', color='Forest Green',
                         category='headphones', images=[{'file':'photo.jpg'}],
                         url='https://www.fairphone.com/shop/buy-fairbuds-xl-1968?color=237')
        self.films = {'youtube':'YouTube-Shorts.mp4', 'tiktok':'TikTok.mp4'}

    def output(self, **overrides):
        kwargs = dict(product=self.prod, trends={}, market='US', films=self.films)
        kwargs.update(overrides)
        write(self.out, **kwargs)
        notes = (self.out/'channels.md').read_text(encoding='utf-8')
        with (self.out/'7days.csv').open(encoding='utf-8-sig',newline='') as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows),7)
        self.assertTrue(all(None not in r and None not in r.values() for r in rows))
        self.assertTrue(all(r['状态']=='待办' and not r['播放量'] and not r['公开链接'] for r in rows))
        self.assertIn('未发布',notes)
        self.assertIn('授权',notes)
        return notes,rows

    def test_localized_comments_and_schedule_revisions(self):
        es = dict(language='es', method='demo', hook='¿Por dónde empezarías?', headline='Un detalle',
                  subline='Una vista de cerca.', cta='¿Qué opinas?')
        notes, rows = self.output(campaign=es)
        self.assertIn('西班牙语发布草稿', notes)
        for row in rows[1:3]:
            self.assertTrue(row['首条评论'].startswith('¿'))
            self.assertIn(row['首条评论'], notes)
        calendar = revision_calendar(self.out/'7days.csv','tiktok',hook='¿Otra vista?')
        (self.out/'campaign.json').write_text(json.dumps(es),encoding='utf8')
        notes, rows = self.output(calendar=calendar)
        self.assertIn('西班牙语发布草稿', notes)
        self.assertEqual(rows[1]['标题或封面短句'], '¿Otra vista?')
        calendar[1][2][11] = 'Mein eigener Kommentar'
        de = dict(language='de', method='demo', hook='Was denkst du?', headline='Im Detail',
                  subline='Ein kurzer Blick.', cta='Was fehlt dir?')
        notes, rows = self.output(campaign=de,calendar=calendar)
        self.assertIn('德语发布草稿', notes)
        self.assertIn('Welches Detail', rows[1]['首条评论'])
        self.assertEqual(rows[2]['首条评论'], 'Mein eigener Kommentar')
        self.assertNotIn('¿',notes)

    def test_headphones(self):
        notes,rows = self.output()
        for term in ['Fairbuds XL Headphones','Forest Green','https://studio.youtube.com/',
                     'https://www.tiktok.com/','频道资料','未发布','channel profile',self.prod['url']]:
            self.assertIn(term,notes)
        self.assertEqual(rows[0]['时区'],'America/New_York')
        for i,d in enumerate(rows):
            self.assertEqual((date.fromisoformat(d['建议日期'])-date.fromisoformat(rows[0]['建议日期'])).days,i)
        for i,k in [(1,'tiktok'),(2,'youtube')]:
            self.assertEqual(rows[i]['成片文件'],self.films[k])
            self.assertIn(self.films[k],notes)
            self.assertEqual(rows[i+2]['成片文件'],self.films[k])
            self.assertIn('48 小时',rows[i+2]['任务'])
            for field in ['标题或封面短句','简介','首条评论']:
                self.assertTrue(rows[i][field] and rows[i][field] in notes)
                self.assertNotIn('https://',rows[i][field])
                self.assertNotEqual(rows[1][field],rows[2][field])
        self.assertNotIn('noise cancellation',notes.lower())
        self.assertNotIn('battery life',notes.lower())

    def test_garment_and_reference(self):
        product = dict(name="Men's Better Sweater Fleece Jacket", color='Stonewash',category='garment')
        source = dict(title='Layering ideas',url='https://example.org/style',date='2026-10-01',
                      angle='LAYER UP',reason='先看轮廓',source='Public search')
        notes,rows=self.output(product=product,market='英国',trends=dict(items=[source],
                   checkedAt='2026-10-02T12:30Z',errors=['private debug data']))
        for value in [*source.values(), product['name'],'Stonewash','部分来源','2026-10-02T12:30Z']:
            self.assertIn(value,notes)
        self.assertNotIn('private debug',notes)
        self.assertNotIn('Fairbuds',notes)
        self.assertEqual(rows[0]['时区'],'Europe/London')
        self.assertIn('colour',rows[1]['首条评论'])
        self.assertNotIn('Layering ideas',rows[1]['简介'])
        self.assertNotIn('Layering ideas',rows[2]['简介'])

    def test_a_dog_walking_alongside_is_not_the_stroller_passenger(self):
        images=[dict(role='product',alt='A blue jogging stroller with three wheels'),
                dict(role='scene',alt='A person walking with a dog alongside'),
                dict(role='product',alt='Side view of the folded stroller')]
        _,rows=self.output(product=dict(name='Urban Series',category='other',images=images))
        self.assertIn('stroller',rows[1]['标题或封面短句'].lower())
        self.assertIn('folded',rows[2]['简介'])
        self.assertNotIn('dog',rows[1]['简介'])
        images[0]['alt']='A dog stroller with three wheels'
        _,rows=self.output(product=dict(name='Travel Series',category='other',images=images))
        self.assertIn('dog',rows[1]['简介'])

    def test_unrecognized_product_and_missing_video(self):
        notes,rows=self.output(product=dict(name='Orb, "02"',category='other'),market='DE',films=None)
        self.assertEqual(notes.count('还没有成片'),2)
        self.assertIn('无可复核的热点',notes)
        self.assertNotIn('mp4',notes)
        self.assertEqual(rows[0]['商品'],'Orb, "02"')
        self.assertTrue(all(not row['成片文件'] for row in rows))
        for term in ['size guide','sneakers','listening','waterproof','订阅转化率 0%']:
            self.assertNotIn(term,notes)

    def test_untrusted_text_missing_fields_and_private_urls(self):
        product=dict(name='=SAMPLE',color='@bad',url='https://store.example/item?access_token=private')
        items=[dict(title='unsafe',url='javascript:alert(1)'),dict(title='bad',url='https://x:y@x.test')]
        notes,rows=self.output(product=product,trends={'items':items},films={'tiktok':'/private/store/demo.mp4'})
        self.assertEqual(rows[0]['商品'],"'=SAMPLE")
        self.assertEqual(rows[1]['成片文件'],'demo.mp4')
        self.assertEqual(rows[2]['成片文件'],'')
        self.assertEqual(notes.count('还没有成片'),1)
        for term in ['private','unsafe','javascript','@bad','x:y']:
            self.assertNotIn(term,notes)
        blank,unused=self.output(product={})
        self.assertIn('请先替换',blank)
        self.assertIn('[Product name]',blank)

    def test_long_title(self):
        _,rows=self.output(product={'name':'Long '+('ABC '*45)})
        self.assertLessEqual(len(rows[2]['标题或封面短句']),100)

    def test_unclassified_items_match_captured_details(self):
        for alt,copy,activity in [
            ('Dog bike trailer, mesh windows and hitch arm','your dog','车轴'),
            ('Folding chair with folded view','folded dimensions','收纳'),
            ('Two wheels and handle','wheels','路面'),
            ('A bicycle on a trail','bike','车型'),
            ('A cat by the water','pet','体型'),
        ]:
            p=dict(name='Outdoor series',category='other',images=[dict(alt=alt)])
            notes,rows=self.output(product=p)
            self.assertIn(copy,notes)
            self.assertIn(activity,str(rows))

    def test_backpack_copy_uses_only_visible_details(self):
        p = dict(name='Transit Pack',color='Rust',category='backpack',images=[])
        plain, _ = self.output(product=p)
        self.assertNotIn('laptop storage', plain)
        self.assertNotIn('Boarding pass', plain)
        self.assertNotIn('front pocket', plain)
        p['images'] = [dict(alt='Boarding pass in the front pocket'),
                       dict(alt='A laptop and tablet in the sleeves')]
        notes, rows = self.output(product=p)
        self.assertIn('Boarding pass',rows[1]['简介'])
        self.assertIn('laptop storage',rows[2]['简介'])
        self.assertIn('Transit Pack in Rust',notes)
        self.assertNotRegex(notes, r'20L|waterproof|fits every|airline approved')

    def test_symlink_cannot_replace_another_file(self):
        self.out.mkdir()
        existing=self.out/'existing.csv'
        existing.write_text('keep',encoding='utf-8')
        (self.out/'7days.csv').symlink_to(existing)
        with self.assertRaises(ValueError):
            self.output()
        self.assertEqual(existing.read_text(encoding='utf-8'),'keep')


if __name__=='__main__':
    unittest.main()
