"""Offline checks of continuous scene edits. Run the encoder tests with IMAGEIO_FFMPEG_EXE."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

if __package__:
    from . import link_campaign, local_assets, motion, revise
else:
    import link_campaign, local_assets, motion, revise

FF=os.environ.get('IMAGEIO_FFMPEG_EXE')
BRIEF=dict(method='scene',hook='Where do you start?',headline='A full demonstration',
           subline='See how the controls move.',cta='Which step would you try first?',examples=[])


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


class TestMotion(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.manifest=self.root/'assets.json'
        self.video=self.root/'private scene.mp4'
        self.video.write_bytes(b'movie')
        self.item=dict(file='motion/'+'a'*20+'.mp4',sha256='a'*64,frames=144,width=960,height=540)
        self.product=dict(name='Desk Fan',motion=[self.item])

    def test_segment_settings(self):
        def spec(**kw):
            self.manifest.write_text(json.dumps(dict(name='Fan',**kw)),encoding='utf-8')
            return local_assets.load(self.manifest)
        clip=dict(file=self.video.name)
        data=spec(videos=[clip,dict(clip,start=.75,duration=2)],simulation=True)
        self.assertEqual(data['ranges'],{1:(0,8),2:(.75,2)})
        self.assertTrue(data['simulation'])
        valid=spec(videos=[clip],simulation=True,framing='keyboard')
        self.assertEqual(valid['framing'],'keyboard')
        for fields in (dict(videos=[clip]),dict(videos=[clip,clip],simulation=True),
                       dict(videos=[dict(clip,start=.2)],simulation=True)):
            with self.assertRaises(ValueError):spec(framing='keyboard',**fields)
        for invalid in (dict(start=True),dict(start=-1),dict(start=14401),dict(duration=16),
                        dict(duration='4'),dict(duration=.95),dict(duration=float('nan'))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                spec(videos=[dict(clip,**invalid)])
        with self.assertRaises(ValueError):spec(videos=[clip],simulation='yes')
        (self.root/'a.png').write_bytes(b'x')
        with self.assertRaises(ValueError):spec(images=[dict(file='a.png')],simulation=True)

    def test_continuity_and_tamper_check(self):
        for wide in (True,False):
            rows=motion.plan(self.product,BRIEF,wide)
            first,last=rows
            self.assertEqual(first['hook'],BRIEF['hook'])
            self.assertEqual(last['cta'],BRIEF['cta'])
            self.assertEqual(last['end'],6)
            self.assertEqual(first['end'],last['start'])
            self.assertEqual(last['sourceFrame'],round(first['end']*24))
            self.assertTrue(first['continuous'] and last['continuous'])
            self.assertEqual(motion.plan(self.product,None,wide,rows),rows)
            last['sourceFrame']=0
            with self.assertRaises(ValueError):
                motion.plan(self.product,None,wide,rows)
        for invalid in (dict(file='../source.mp4'),dict(sha256='b'*64),dict(frames=23),dict(frames=361)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                motion.validate([dict(self.item,**invalid)])

    def test_disclosure(self):
        for wide in (True,False):
            rows=motion.plan(self.product,BRIEF,wide)
            self.assertNotIn('SIMULATED',motion._titles(self.product,rows,wide))
            self.assertIn('SIMULATED',motion._titles(dict(self.product,concept=True),rows,wide))
            self.assertIn('SIMULATED',motion._titles(dict(self.product,simulation=True),rows,wide))

    def test_language_and_simulation_framing(self):
        for lang,words in (('en','AIRFLOW'),('es','SIMULADO'),('de','LUFTSTROM')):
            product=dict(self.product,simulation=True,framing='keyboard')
            self.assertTrue(motion._keyboard(product))
            self.assertFalse(motion._keyboard(dict(self.product,simulation=True)))
            self.assertFalse(motion._keyboard(dict(self.product,framing='keyboard')))
            self.assertNotIn('crop=624',motion._layout(0,True,False,True))
            self.assertNotIn('crop=624',motion._layout(0,False,False))
            self.assertIn('crop=624',motion._layout(0,False,False,True))
            for wide in (True,False):
                rows=motion.plan(product,dict(BRIEF,language=lang),wide)
                revised=motion.plan(product,None,wide,previous=rows)
                self.assertIn(words,motion._titles(product,revised,wide))

    def movie(self,pattern):
        subprocess.run([FF,'-loglevel','error','-nostdin','-y','-f','lavfi','-i',pattern,
                        '-f','lavfi','-i','anullsrc=sample_rate=44100:channel_layout=mono',
                        '-metadata','title=source-label','-t','4','-c:v','libx264','-threads','2',
                        '-c:a','aac',str(self.video)],check=True,timeout=30)

    @unittest.skipUnless(FF,'Set IMAGEIO_FFMPEG_EXE for real local encodes')
    def test_frozen_video_is_not_a_scene(self):
        self.movie('color=blue:size=480x270:rate=24')
        with self.assertRaisesRegex(ValueError,'没有检测到'):
            motion.extract(FF,self.root,dict(videos=[(self.video,'scene')]))
        self.assertFalse((self.root/'motion').exists())

    def check_motion(self,path,wide):
        # Sample inside the action, away from titles and blurred background.
        crop='480:200:550:240' if wide else '480:200:110:550'
        result=subprocess.run([FF,'-nostdin','-xerror','-threads','2','-i',str(path),'-an',
            '-vf','crop='+crop+',scale=32:24:flags=area,format=gray','-f','rawvideo','-'],
            check=True,capture_output=True,timeout=40)
        header=result.stderr.split(b'Output #')[0]
        self.assertNotIn(b'Audio:',header)
        self.assertNotIn(b'source-label',header)
        self.assertIn(b'1280x720' if wide else b'720x1280',header)
        pixels=32*24
        data=result.stdout
        self.assertEqual(len(data),54*pixels)
        for offset in (0,30):
            changes=0
            for i in range(offset,offset+23):
                a,b=data[i*pixels:(i+1)*pixels],data[(i+1)*pixels:(i+2)*pixels]
                changes+=sum(abs(x-y)>5 for x,y in zip(a,b))>5
            self.assertGreater(changes,15)

    @unittest.skipUnless(FF,'Set IMAGEIO_FFMPEG_EXE for real local encodes')
    def test_two_real_exports_and_recut(self):
        self.movie('testsrc2=size=480x270:rate=24')
        data=dict(name='Demo product',videos=[dict(file=self.video.name,start=.5,duration=1.25),
                                              dict(file=self.video.name,start=2,duration=1)])
        self.manifest.write_text(json.dumps(data),encoding='utf-8')
        brief=self.root/'brief.json'
        brief.write_text(json.dumps(BRIEF),encoding='utf-8')
        out=self.root/'out'
        new=self.root/'revision'
        tools=(FF,None,{})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(link_campaign.run(None,'US',out,tools,assets=self.manifest,campaign=brief,bundle=True))
        product=read(out/'product.json')
        clips=product['motion']
        self.assertNotIn(self.video.name,json.dumps(product))
        self.assertEqual([c['sourceStart'] for c in clips],[.5,2])
        self.assertEqual([c['frames'] for c in clips],[30,24])
        self.assertEqual(read(out/'report.json')['motion']['kind'],'local-video')
        for key in ('YouTube','TikTok'):
            self.check_motion(out/(key+'.mp4'),key=='YouTube')
            rows=read(out/(key+'-shots.json'))
            self.assertEqual([r['source'] for r in rows],[clips[i]['file'] for i in (0,1,1)])
            self.assertEqual([r['sourceFrame'] for r in rows],[0,0,12])
            self.assertEqual(rows[-1]['end'],2.25)
        self.video.unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            revise.run(out,new,'tiktok',tools,hook='¿Qué paso probarías primero?')
        self.check_motion(new/'TikTok.mp4',False)
        self.assertEqual(read(new/'TikTok-shots.json')[0]['headline'],'¿Qué paso probarías primero?')
        self.assertEqual(motion.digest(out/'YouTube.mp4'),motion.digest(new/'YouTube.mp4'))
        path=motion.checked(new,clips[0])
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):motion.checked(new,clips[0])
        motion.checked(out,clips[0])


if __name__=='__main__':
    unittest.main()
