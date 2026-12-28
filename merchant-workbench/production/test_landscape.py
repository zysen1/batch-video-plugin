"""Offline landscape checks. Set LANDSCAPE_OUTPUT and IMAGEIO_FFMPEG_EXE for the real export."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import reels
else:
    import reels

BRIEF = dict(method='demo', hook='Where would you start?', headline='A closer look.',
             subline='Inspect the nozzle and rear intake.', cta='Which detail matters most?', examples=[])
PRODUCT = dict(name='Fan Concept', category='other', modelType='jetfan',
               images=[dict(file='images/'+name+'.png', view=name, role=role, alt=alt) for name,role,alt in
                       [('hero','product','First view'),('nozzle','detail','Nozzle'),
                        ('rear','detail','Intake grille'),('side','product','Side')]])


class LandscapeTest(unittest.TestCase):
    def test_safe_columns_retain_long_approved_copy(self):
        words='What would you reach for when cleaning narrow spaces between the keys?'
        for text in (words,'W'*72,'m'*72,'Supercalifragilisticexpialidocious '*2, ' ". / & " '*10):
            for width in [410,470]:
                size,rows=reels._wide_wrap(text,width,247,85)
                self.assertEqual(''.join(rows).replace(' ',''),text.replace(' ',''))
                self.assertLessEqual(len(rows)*size,247)
                self.assertTrue(all(reels._wide_width(s)*size<=width+.01 for s in rows))
        self.assertEqual(reels._wide_wrap('Small gaps. Short nozzle.',470,330,85)[1],
                         ['Small gaps.','Short nozzle.'])
        event=dict(headline=words, subtitle='W'*100)
        for reverse in [False,True]:
            ass=reels._wide_copy(0,3,PRODUCT,event,0,5,reverse,False,'FF7700')
            self.assertIn('keys?',ass)
            self.assertEqual(ass.count('W'),101)

    def test_native_plan_has_details_an_alternate_view_and_the_turntable(self):
        shots=reels._wide_plan(PRODUCT,True,BRIEF)
        self.assertEqual(shots[0]['hook'],BRIEF['hook'])
        self.assertEqual(shots[-1]['cta'],BRIEF['cta'])
        self.assertEqual(shots[0]['subtitle'],BRIEF['subline'])
        self.assertTrue(all(a['end']==b['start'] for a,b in zip(shots,shots[1:])))
        self.assertEqual({s['source'] for s in shots},{p['file'] for p in PRODUCT['images']}|{reels.SEQUENCE})
        spin=next(s for s in shots if s['role']=='3d')
        self.assertAlmostEqual(spin['end']-spin['start'],2)
        self.assertNotIn('opener',shots[0])
        for method in ('problem','scene','demo'):
            cuts=reels._wide_plan(PRODUCT,False,dict(BRIEF,method=method))
            self.assertTrue(all(s['source']!=reels.SEQUENCE and s['method']==method for s in cuts))
        shots[0]['headline']='A new approved line'
        self.assertEqual(reels._wide_plan(PRODUCT,True,BRIEF,shots),shots)

    def test_missing_local_or_foreign_assets_fail_before_encoding(self):
        with TemporaryDirectory() as tmp:
            for name in ['../other.png','https://example.org/p.png','images/missing.png',reels.SEQUENCE]:
                p=dict(PRODUCT,images=[dict(role='product',file=name)])
                with self.assertRaises(RuntimeError):
                    reels.compose_landscape(None,tmp,p,False,{},campaign=BRIEF)
                self.assertFalse((Path(tmp)/'YouTube.mp4').exists())

    @unittest.skipUnless(os.getenv('LANDSCAPE_OUTPUT') and os.getenv('IMAGEIO_FFMPEG_EXE'),
                         'Set LANDSCAPE_OUTPUT and IMAGEIO_FFMPEG_EXE for real encode checks')
    def test_real_master_decodes_full_frame_without_bars(self):
        out=Path(os.environ['LANDSCAPE_OUTPUT'])
        ff=os.environ['IMAGEIO_FFMPEG_EXE']
        shots=json.loads((out/'YouTube-shots.json').read_text(encoding='utf-8'))
        brief=json.loads((out/'campaign.json').read_text(encoding='utf-8'))
        self.assertEqual((shots[0]['headline'],shots[-1]['headline']),(brief['hook'],brief['cta']))
        self.assertTrue(all(s['layout']=='landscape' for s in shots))
        self.assertGreater((out/'YouTube-check.jpg').stat().st_size,1000)
        result=subprocess.run([ff,'-nostdin','-xerror','-threads','2','-i',str(out/'YouTube.mp4'),
            '-filter_threads','1','-vf','scale=160:90:flags=area,format=gray','-f','rawvideo','-'],
            capture_output=True,check=True,timeout=90)
        info=result.stderr.decode('utf-8','replace')
        for pattern in ('Video: h264','1280x720','SAR 1:1','DAR 16:9',r'\b24 fps'):
            self.assertRegex(info,pattern)
        self.assertNotIn('Audio:',info)
        self.assertEqual(len(result.stdout),round(shots[-1]['end']*24)*160*90)
        for shot in shots:
            index=int((shot['start']+shot['end'])*12)
            frame=result.stdout[index*14400:(index+1)*14400]
            for edge in (frame[:160],frame[-160:],frame[::160],frame[159::160]):
                self.assertGreater(max(edge),18)


if __name__=='__main__':
    unittest.main()
