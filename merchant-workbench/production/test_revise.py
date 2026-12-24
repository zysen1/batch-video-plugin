"""Offline revision checks. Set REVISION_PROOFS for launcher-generated outputs."""
import csv
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import revise, channels, reels
else:
    import revise, channels, reels


def table(folder):
    with (folder/'7days.csv').open(encoding='utf-8-sig',newline='') as handle:
        return list(csv.reader(handle))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class RevisionTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.src = self.root/'original'
        self.src.mkdir()
        self.dst = self.root/'new'
        self.product = dict(name='Everyday item',color='Blue',category='other',
                            images=[dict(file='images/a.jpg',role='product')])
        channels.write(self.src,self.product,{},'US',revise.CLIPS)

    def test_calendar_preserves_edits_results_and_unselected_copy(self):
        before=table(self.src)
        before[1][-1]='Need to check sizes'
        before[2][12:16]=['已完成','14:02','https://example.com/post','123']
        before[2][10]='Seller draft. First CTA.'
        with (self.src/'7days.csv').open('w',encoding='utf-8-sig',newline='') as h:
            csv.writer(h).writerows(before)
        first=date(2028,2,26)
        revised=channels.revision_calendar(self.src/'7days.csv','tiktok','Is it for you?',
                                            'New CTA.',first,'First CTA.')
        channels.write(self.dst,self.product,{},'US',revise.CLIPS,calendar=revised)
        after=table(self.dst)
        self.assertEqual(after[1][1:],before[1][1:])
        self.assertEqual(after[2][12:],before[2][12:])
        self.assertEqual(after[2][9:11],['Is it for you?', 'Seller draft. New CTA.'])
        self.assertNotIn('First CTA.',(self.dst/'channels.md').read_text(encoding='utf-8'))
        self.assertEqual([r[0] for r in after[1:]],[(first+timedelta(days=i)).isoformat() for i in range(7)])
        self.assertEqual(table(self.src),before)

    def test_paths_and_symlinks_must_stay_inside_source(self):
        for target in (self.src,self.src/'inside',self.root/'missing'/'other',self.root/'..'/'escape'):
            with self.assertRaises(ValueError):
                revise._paths(self.src,target)
        outside=self.root/'private.jpg'
        outside.write_text('private')
        (self.src/'a.jpg').symlink_to(outside)
        (self.src/'images').symlink_to(self.root,target_is_directory=True)
        for key in ('a.jpg','images/private.jpg','../private.jpg'):
            with self.assertRaises(ValueError):
                revise._file(self.src,key)
        for key in ('images/../../private.jpg','images/.hidden.py','images/a.png%20','http://foo/x.jpg'):
            self.assertIsNone(revise.IMAGE.fullmatch(key))

    def test_noop_and_invalid_parameters_do_not_create_a_project(self):
        for fields in ({},{'hook':'Hello\nworld'},{'hook':'A'*73},{'cta':'  '},
                       {'cta':r'Bye {\pos(0,0)}'},{'cta':'=HYPERLINK(A1)'},
                       {'start_date':'2027-02-29'},{'start_date':'20270101'},{'start_date':'9999-12-31'}):
            with self.assertRaises(ValueError):
                revise.run(self.src,self.dst,'youtube',(None,None,{}),**fields)
            self.assertFalse(self.dst.exists())

    def test_rejects_out_of_project_media_and_time_gaps(self):
        item=dict(source='images/a.jpg',headline='A',shot='',start=0,end=1)
        valid=[item,dict(item,start=1,end=2)]
        self.assertEqual(revise._timeline(valid,{'images/a.jpg'},False),valid)
        for invalid in [dict(source='/tmp/a.jpg'),dict(source='model/frames/%04d.png'),
                        dict(end=23.456),dict(start=1.5),dict(end=float('inf'))]:
            with self.assertRaises(ValueError):
                revise._timeline([item,{**valid[1],**invalid}],{'images/a.jpg'},False)

    def test_date_only_needs_neither_model_nor_encoder(self):
        report=dict(product=self.product['name'],market='US',model=False,notes=[],clips=revise.CLIPS,
                    disclosure='For review.')
        for name,rec in [('product',self.product),('report',report),('trends',{'items':[]})]:
            (self.src/(name+'.json')).write_text(json.dumps(rec),encoding='utf-8')
        (self.src/'images').mkdir()
        (self.src/'images'/'a.jpg').write_bytes(b'\xff\xd8\xff1234')
        (self.src/'private-notes.txt').write_text('do not copy')
        item=dict(source='images/a.jpg',headline='A',shot='',start=0,end=1)
        for clip in revise.CLIPS.values():
            (self.src/clip).write_bytes(b'1234')
            (self.src/(clip[:-4]+'-check.jpg')).write_bytes(b'4567')
            (self.src/(clip[:-4]+'-shots.json')).write_text(json.dumps([item,dict(item,start=1,end=2)]))
        with patch.object(reels,'compose',side_effect=AssertionError('unexpected rendering')),patch('builtins.print'):
            revise.run(self.src,self.dst,'youtube',(None,None,{}),start_date='2027-03-04')
        self.assertEqual(table(self.dst)[1][0],'2027-03-04')
        self.assertFalse((self.dst/'private-notes.txt').exists())
        for clip in revise.CLIPS.values():
            self.assertEqual(digest(self.src/clip),digest(self.dst/clip))
            self.assertFalse((self.src/clip).samefile(self.dst/clip))

    @unittest.skipUnless(os.getenv('REVISION_PROOFS'),'Set REVISION_PROOFS for actual CLI outputs')
    def test_cli_evidence(self):
        root=Path(os.environ['REVISION_PROOFS'])
        original,tt,shifted,yt=(root/k for k in ('original','tiktok-edit','date-only','youtube-edit'))
        for name in ['YouTube-Shorts.mp4','TikTok.mp4','model/product.blend','model/product.glb',
                     'TikTok-shots.json','YouTube-Shorts-shots.json']:
            self.assertEqual(digest(tt/name),digest(shifted/name))
        self.assertEqual(digest(original/'YouTube-Shorts.mp4'),digest(tt/'YouTube-Shorts.mp4'))
        self.assertEqual(digest(shifted/'TikTok.mp4'),digest(yt/'TikTok.mp4'))
        self.assertEqual(table(tt)[1][0],'2027-01-04')
        self.assertEqual(table(yt)[1][0],'2027-02-26')
        self.assertEqual(table(yt)[-1][0],'2027-03-04')
        for day in range(1,8):
            self.assertEqual(table(tt)[day][1:],table(shifted)[day][1:])
        for key,row in [('tiktok',2),('youtube',3)]:
            clip=revise.CLIPS[key]
            self.assertNotEqual(digest(original/clip),digest(yt/clip))
            file=clip[:-4]+'-shots.json'
            old=json.loads((original/file).read_text())
            new=json.loads((yt/file).read_text())
            self.assertEqual([(q['start'],q['end'],q['source']) for q in new],
                             [(q['start'],q['end'],q['source']) for q in old])
            for value in [new[0]['hook'],new[-1]['cta']]:
                self.assertIn(value,' '.join(table(yt)[row][9:12]))
                for name in ['channels.md','打开审片.html']:
                    self.assertIn(value,(yt/name).read_text(encoding='utf-8'))


if __name__=='__main__':
    unittest.main()
