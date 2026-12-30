"""Check shot selection, safe headings and optional actual FFmpeg exports."""
import json
import os
from pathlib import Path
import re
import unittest

if __package__:
    from . import reels
else:
    import reels


def photo(name,role='product',alt=''):
    return dict(file='images/'+name+'.png',role=role,alt=alt,width=900,height=900)


class ReelsTest(unittest.TestCase):
    def setUp(self):
        self.product=dict(name='Day pack 18L',category='backpack',color='Red',
                          images=[photo('hero'),photo('work','scene'),photo('street','scene'),
                                  photo('pass','detail','A boarding pass in the front pocket'),
                                  photo('wear','model'),photo('pc','detail','A laptop and tablet')])

    def test_two_distinct_channel_edits_with_supported_details(self):
        yt,tt=(reels.plan(self.product,True,v,'PACK FOR A TRIP') for v in (True,False))
        self.assertNotEqual(yt[0][0]['file'],tt[0][0]['file'])
        self.assertIn('18L',tt[0][2])
        self.assertIn('Pack for a trip',yt[0][2])
        self.assertIn('Laptop storage',[s[2] for s in yt])
        self.assertIn('Boarding pass',[s[2] for s in tt])
        for shots in (yt,tt):
            self.assertEqual(len(shots),6)
            self.assertEqual(shots[-1][0]['file'],'images/hero.png')
            self.assertEqual([s[3] for s in shots if not s[0]],['3D STUDY'])
            self.assertNotRegex(str(shots),r'360|EVERY ANGLE|ALL ANGLES')
            self.assertTrue(all(s[1]>=24 for s in shots))

    def test_campaign_details_keep_labels_or_distinct_numbers_in_both_layouts(self):
        brief=dict(method='demo',hook='Dust in the gaps?',headline='Meet the fan',
                   subline='Look inside',cta='See the full kit')
        rear=photo('rear','detail','图片2')
        nozzle=photo('nozzle','detail','图片3')
        p=dict(name='Fan',category='other',images=[photo('hero'),rear,nozzle])
        def titles():
            vertical=reels.plan(p,False,False,'',campaign=brief)
            horizontal=reels._wide_plan(p,False,brief)
            return [s[2] for s in vertical],[s['headline'] for s in horizontal]
        for lines in titles():
            self.assertEqual(lines,[brief['hook'],'Detail 01','Detail 02',brief['headline'],brief['cta']])
        rear['displayLabel']='Rear intake grille'
        nozzle['displayLabel']='Short nozzle'
        for lines in titles():
            self.assertEqual(lines,[brief['hook'],'Rear intake grille','Short nozzle',brief['headline'],brief['cta']])
        brief['method']='problem'
        for lines in titles():
            self.assertEqual(lines,[brief['hook'],brief['headline'],'Short nozzle',brief['cta']])
        brief['method']='scene'
        for lines in titles():
            self.assertEqual(lines,[brief['hook'],brief['headline'],'Rear intake grille','Short nozzle',brief['cta']])

    def test_nozzle_first_keeps_colour_clear_of_name_during_reveal(self):
        p=dict(name='Turbo Jet Fan Concept',color='Graphite',category='other')
        shot=(photo('nozzle','detail'),50,'Dust in keyboard gaps or car vents?','',1)
        for yt in (False,True):
            _,_,tags=reels.graphic(0,2,shot,0,5,p,yt,exact=True)
            name=next(t for t in tags.splitlines() if 'Turbo Jet Fan Concept' in t)
            shade=next(t for t in tags.splitlines() if 'Graphite' in t)
            reveal=int(re.search(r'\\move\(48,(\d+)',name)[1])
            small=int(re.search(r'\\pos\(48,(\d+)',shade)[1])
            self.assertGreaterEqual(small-reveal,48)
            self.assertLessEqual(small+30,1110)

    def test_sparse_or_unknown_product_no_invented_claims(self):
        p={'name':'Studio object','category':'other','images':[photo('one')]*2}
        shots=reels.plan(p,False,True,'')
        self.assertEqual(len(shots),3)
        self.assertTrue(all(shot[0] for shot in shots))
        self.assertNotRegex(str(shots),r'3D|pocket|headband|collar|capacity|laptop')
        with self.assertRaisesRegex(RuntimeError,'商品图'):
            reels.plan(dict(images=[]),False,False,'')
        self.assertEqual(reels.capacity(dict(name='Generic bag',category='backpack')),'')
        self.assertEqual(reels.feature(photo('one','detail','Product photo'),'headphones'),('',''))

    def test_long_subjects_keep_their_full_view_and_scene_priority(self):
        hero=photo('hero','product','Side view of a bike trailer with tow arm extended')
        scene=photo('scene','product','Dog sitting in a trailer outside')
        detail=photo('detail','detail','Hitch arm and rear axle')
        self.assertTrue(reels.wide_subject(hero))
        self.assertFalse(reels.wide_subject(scene))
        p=dict(name='Travel kit',category='other',images=[hero,scene,detail])
        shots=reels.plan(p,True,True,'')
        self.assertEqual(shots[0][0],scene)
        self.assertIn('The bike connection',[s[2] for s in shots])
        self.assertEqual(shots[-1][0],hero)
        self.assertTrue(all(s[-1]==1 for s in shots))

    def test_ass_protects_placement_on_first_frame(self):
        for hero in (True,False):
            text=reels.label(0,1,'WWW '+('高山'*26)+r'{\pos(0,0)}',12,120,100,'FFFFFF',80,hero)
            self.assertIn(r'\move(44,138,44,120,0,200)',text)
            self.assertNotIn(r'\pos(0,0)',text)
            self.assertEqual(text.count('{'),1)
            self.assertNotIn('0:-',text)
        for yt in (True,False):
            shots=reels.plan(self.product,True,yt,'')
            _,_,tags=reels.graphic(0,1,shots[0],0,len(shots),self.product,yt)
            self.assertNotIn(r'\move(-',tags)
            self.assertTrue(re.search(r'\\move\(48,',tags))

    @unittest.skipUnless(os.getenv('OPS_OUTPUT'),'Set OPS_OUTPUT to a completed dual-channel campaign')
    def test_real_exports_with_model_and_attribution(self):
        folder=Path(os.environ['OPS_OUTPUT'])
        timings=[]
        for stem in ('TikTok','YouTube-Shorts'):
            clip=folder/(stem+'.mp4')
            self.assertIn(b'ftyp',clip.read_bytes()[:16])
            self.assertTrue((folder/(stem+'-check.jpg')).stat().st_size>1000)
            shots=json.loads((folder/(stem+'-shots.json')).read_text())
            self.assertEqual(shots[0]['start'],0)
            self.assertTrue(all(a['end']==b['start'] for a,b in zip(shots,shots[1:])))
            evidence=json.loads((folder/'trends.json').read_text())['items']
            for shot in shots:
                if shot.get('topicSource'):
                    self.assertIn(shot['topicSource'],[r['url'] for r in evidence])
            self.assertTrue(any(s['role']=='3d' and s['shot']=='3D STUDY' for s in shots))
            self.assertEqual(len(list((folder/'model'/'frames').glob('*.png'))),24)
            timings.append(shots[-1]['end'])
        self.assertLess(timings[0],timings[1])


if __name__=='__main__':
    unittest.main()
