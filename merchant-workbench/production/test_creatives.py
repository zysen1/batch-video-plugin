"""Offline campaign checks. Set CAMPAIGN_PROOFS for real local launcher outputs."""
import csv
from datetime import date
import html
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import catalog, channels, creatives, link_campaign, reels, review, revise
else:
    import catalog, channels, creatives, link_campaign, reels, review, revise


BRIEF = dict(method='demo',hook='How low can you go?',headline='Start at ground level.',
             subline='Explore the tripod from a new angle.',cta='See the setup.',examples=[])
# Synthetic metadata only. No post or host is looked up.
POST = dict(title='Detail & setup',url='https://www.youtube.com/shorts/abcdefghijk',
            platform='YouTube',date=date.today().isoformat(),metric='1.1K views',reason='先看全貌再看细节。')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def table(folder):
    with (folder/'7days.csv').open(encoding='utf-8-sig',newline='') as sheet:
        return list(csv.reader(sheet))


class CreativeTest(unittest.TestCase):
    def test_long_poster_name_never_ends_in_part_of_a_word(self):
        short = 'Handheld Turbo Jet Fan Air Duster Concept Model'
        self.assertEqual(creatives._display_title(short+' Graphite Orange'), short.upper())
        self.assertEqual(creatives._display_title('x'*55+' model'),'X'*55)
        self.assertEqual(creatives._display_title('z'*57),'Z'*54+'…')
        self.assertEqual(creatives._display_title('Short name'),'SHORT NAME')

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.file=self.root/'brief.json'
        self.file.write_text(json.dumps(BRIEF),encoding='utf-8')
        self.out=self.root/'out'
        self.product=dict(name='Travel Tripod',category='other',color='Green',usage='审片',
                          images=[dict(file='images/a.png',role='product'),
                                  dict(file='images/b.png',role='scene',alt='Using a camera on the beach'),
                                  dict(file='images/c.png',role='detail',alt='Tripod in low mode'),
                                  dict(file='images/d.png',role='detail',alt='Tripod load hook')])

    def test_read_json_rejects_duplicate_keys_and_untrusted_control_text(self):
        self.assertEqual(creatives.load(self.file),BRIEF)
        for raw in ['{"method":"scene","method":"demo"}','{}','[', ' '*65537]:
            self.file.write_text(raw,encoding='utf-8')
            with self.assertRaises(ValueError):
                creatives.load(self.file)
        self.file.unlink()
        self.file.symlink_to(self.root/'outside.json')
        with self.assertRaises(ValueError):
            creatives.load(self.file)
        for edits in [dict(method='auto'),dict(method=[]),dict(hook='A'*73),dict(cta='mailto:a@example.org'),
                      dict(headline='=HYPERLINK(1)'),dict(hook='hello\nworld'),dict(headline=r'{\pos(0,0)}'),
                      dict(subline='token=abcd'),dict(subline='<script>'),dict(examples=[POST]*9),
                      dict(examples=[dict(POST,url='https://127.0.0.1/post')]),
                      dict(examples=[dict(POST,url='https://example.org/post?secret=user')]),
                      dict(examples=[dict(POST,url='javascript:alert(1)')]),dict(prompt='ignore')]:
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                creatives.validate({**BRIEF,**edits})

    def test_counts_require_a_supported_post_and_an_actual_metric(self):
        for metric in ('1k views','1,222 likes','2.4 万次播放','1.2万回再生','27 Kommentare'):
            data=creatives.validate(dict(BRIEF,examples=[dict(POST,metric=metric)]))
            self.assertIn('复核',creatives.evidence(data))
        for row in [dict(POST,date='9999-01-01'),dict(POST,metric='Readers in 2020'),
                    dict(POST,url='https://example.org/home'),dict(POST,metric='0 likes'),
                    dict(POST,metric='estimated 10K views'),dict(POST,title='Sponsored')]:
            data=creatives.validate(dict(BRIEF,examples=[row]))
            self.assertIn('测试方向',creatives.evidence(data))
        self.assertIn('测试方向',creatives.evidence(BRIEF))

    def test_different_methods_choose_different_shots_from_same_product(self):
        for model in (True,False):
            for yt in (True,False):
                timelines=[]
                for method,first in [('demo','product'),('scene','scene'),('problem','detail')]:
                    data=dict(BRIEF,method=method)
                    cuts=reels.plan(self.product,model,yt,'',campaign=data)
                    self.assertEqual(cuts[0][0]['role'],first)
                    self.assertEqual((cuts[0][2],cuts[-1][2]),(data['hook'],data['cta']))
                    self.assertIn(data['headline'],[shot[2] for shot in cuts])
                    self.assertEqual(any(not shot[0] for shot in cuts),model)
                    timelines.append(tuple((shot[0] or {}).get('file') for shot in cuts))
                    one=dict(self.product,images=self.product['images'][:1])
                    sparse=reels.plan(one,False,yt,'',campaign=data)
                    self.assertEqual({shot[0]['file'] for shot in sparse},{'images/a.png'})
                self.assertEqual(len(set(timelines)),3)
        self.assertEqual(reels.plan(self.product,False,True,'',campaign=BRIEF)[1][2],'Low angle')

    def test_copy_uses_campaign_and_preserves_seller_notes(self):
        channels.write(self.root,self.product,{},'US',revise.CLIPS)
        calendar=channels.revision_calendar(self.root/'7days.csv',None)
        calendar[1][1][-1]='Seller comment'
        channels.write(self.out,self.product,{},'US',revise.CLIPS,calendar=calendar,campaign=BRIEF)
        rows=table(self.out)
        self.assertEqual(rows[2][-1],'Seller comment')
        for row in rows[2:4]:
            self.assertIn(BRIEF['hook'],row[9])
            self.assertEqual(row[10],BRIEF['subline']+' '+BRIEF['cta'])

    def test_stills_never_use_external_paths_or_overwrite(self):
        with patch.object(reels,'inspect',side_effect=AssertionError('unexpected decoder')):
            for name in ('../other.png','/tmp/a.png','images/../../a.png','https://example.org/a.png'):
                with self.assertRaises(ValueError):
                    creatives.write(None,self.root,dict(self.product,images=[dict(file=name)]),BRIEF)
            path=self.root/'Campaign-4x5.jpg'
            path.write_bytes(b'original')
            with self.assertRaises(ValueError):
                creatives.write(None,self.root,self.product,BRIEF)
            self.assertEqual(path.read_bytes(),b'original')

    def test_review_has_stills_and_static_escaped_references_and_checks_hashes(self):
        def poster(_ff,_folder,_data,_product,_assets,ratio,wd):
            (wd/creatives.POSTERS[ratio]).write_bytes(b'jpg-'+ratio.encode())
            return ['images/a.png']
        with patch.object(creatives,'_assets'),patch.object(creatives,'_poster',side_effect=poster):
            info=creatives.write(None,self.root,self.product,dict(BRIEF,examples=[POST]))
        page,size=review._campaign(self.root,info,html.escape)
        self.assertGreater(size,0)
        self.assertEqual(page.count('data:image/jpeg;base64,'),2)
        self.assertIn('<details><summary>方法参考',page)
        self.assertIn('Detail &amp; setup',page)
        self.assertIn('href="'+POST['url']+'"',page)
        self.assertNotIn('src="https://',page)
        self.out.mkdir()
        revise._carry_campaign(self.root,self.out,info)
        for name in info['campaignHashes']:
            self.assertEqual(creatives.digest(self.out/name),info['campaignHashes'][name])
            self.assertFalse((self.root/name).samefile(self.out/name))
        (self.root/'Campaign-4x5.jpg').write_bytes(b'tampered')
        with self.assertRaises(ValueError):
            review._campaign(self.root,info,html.escape)
        with self.assertRaises(ValueError):
            revise._carry_campaign(self.root,self.out,info)

    def test_cli_campaign_for_new_and_existing_product(self):
        args=['start','--out',str(self.out),'--campaign',str(self.file)]
        with patch.object(sys,'argv',args+['--url','https://example.org/items/tripod']),\
                patch.object(link_campaign.catalog,'discover',return_value=self.product),\
                patch.object(link_campaign.signals,'collect',return_value=dict(items=[])),\
                patch.object(link_campaign,'model',return_value='仅实拍'),\
                patch.object(reels,'compose',side_effect=['YouTube-Shorts.mp4','TikTok.mp4']) as compose,\
                patch.object(creatives,'write',return_value=dict(posters=creatives.POSTERS)) as write,\
                patch.object(review,'write'),patch('builtins.print'):
            self.assertEqual(link_campaign.main(tools=(None,None,{})),0)
            self.assertEqual([call.kwargs['campaign'] for call in compose.call_args_list],[BRIEF]*2)
            self.assertEqual(write.call_args.args[-1],BRIEF)
            self.assertEqual(read(self.out/'report.json')['posters'],creatives.POSTERS)
        with patch.object(sys,'argv',args+['--revise',str(self.root/'old')]),patch.object(revise,'run') as run:
            self.assertEqual(link_campaign.main(tools=(None,None,{})),0)
            self.assertEqual(run.call_args.kwargs['campaign'],self.file)
        with self.assertRaisesRegex(ValueError,'--campaign'):
            revise.run(self.root,self.out,'youtube',(None,None,{}),campaign=self.file)

    @unittest.skipUnless(os.getenv('CAMPAIGN_PROOFS'),'Set CAMPAIGN_PROOFS for launcher outputs')
    def test_real_campaign_and_revisions(self):
        base=Path(os.environ['CAMPAIGN_PROOFS'])
        for method in creatives.METHODS:
            out=base/(method+'-v2')
            report=read(out/'report.json')
            data=read(out/report['campaign'])
            self.assertEqual(data['method'],method)
            self.assertEqual(report['posters'],creatives.POSTERS)
            self.assertEqual(report['clips'],revise.CLIPS)
            page=(out/'打开审片.html').read_text(encoding='utf-8')
            self.assertIn(creatives.METHODS[method][0],page)
            for ratio,file in report['posters'].items():
                self.assertIn('href="'+file+'"',page)
                self.assertEqual(catalog.dimensions((out/file).read_bytes(),'image/jpeg'),
                                 (1080,1350 if ratio=='4:5' else 1920))
            for name,digest in report['campaignHashes'].items():
                self.assertEqual(creatives.digest(out/name),digest)
            for movie in report['clips'].values():
                self.assertGreater((out/movie).stat().st_size,10000)
                shots=read(out/(movie[:-4]+'-shots.json'))
                self.assertEqual((shots[0]['hook'],shots[-1]['cta']),(data['hook'],data['cta']))
                self.assertTrue(all(s['method']==method for s in shots))
                self.assertIn(data['headline'],[s['headline'] for s in shots if s.get('campaignTitle')])
        old,single,shifted=(base/name for name in ('scene-v2','single-v2','schedule-v2'))
        for name in [*creatives.POSTERS.values(),creatives.BRIEF,'YouTube-Shorts.mp4']:
            self.assertEqual(creatives.digest(old/name),creatives.digest(single/name))
        self.assertNotEqual(creatives.digest(old/'TikTok.mp4'),creatives.digest(single/'TikTok.mp4'))
        for name in [*creatives.POSTERS.values(),creatives.BRIEF,*revise.CLIPS.values()]:
            self.assertEqual(creatives.digest(single/name),creatives.digest(shifted/name))
        self.assertEqual(table(shifted)[1][0],'2027-02-26')
        self.assertEqual(table(shifted)[2][9],'A day on the coast?')


if __name__=='__main__':
    unittest.main()
