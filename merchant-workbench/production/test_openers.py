"""Offline creative checks. For encoding checks use OPS_OUTPUT and IMAGEIO_FFMPEG_EXE."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import link_campaign as campaign, reels, revise
else:
    import link_campaign as campaign
    import reels, revise


class OpenerTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.product=dict(name='Everyday item',category='other',color='Green',usage='审片',
                          images=[dict(file='images/scene.png',role='scene'),
                                  dict(file='images/main.png',role='product')])

    def test_styles_have_distinct_transitions_and_prioritize_the_product(self):
        self.assertEqual(set(reels.STYLES),{'dive','drift','splash','camp','rocket','cover'})
        default=reels.plan(self.product,True,False,'')
        self.assertEqual(default[0][0]['role'],'scene')
        for model in (False, True):
            for yt in (False,True):
                effects=set()
                for style in reels.STYLES:
                    spec=reels.opening_spec(style,model,yt)
                    self.assertEqual(bool(spec['foreground']),model)
                    self.assertEqual(spec['style'],style)
                    effects.add(spec['transition'])
                    plan=reels.plan(self.product,model,yt,'',style=style)
                    self.assertEqual(plan[0][0]['file'],'images/main.png')
                    self.assertLess(spec['blendFrames'],plan[0][1])
                self.assertEqual(len(effects),len(reels.STYLES))

    def test_stroller_detail_keeps_the_wheel_and_the_real_fold(self):
        def image(name,role,alt,width):
            return dict(file=name,role=role,alt=alt,width=width,height=width)
        product=dict(self.product,images=[
            image('hero','product','Stroller with three wheels',900),
            image('side','product','Side view of the stroller with three wheels',1200),
            image('canopy','detail','Canopy, shown folded back and extended',1100),
            image('wheel','detail','Detail of front swivel wheel',500),
            image('frame','product','Stroller folded with frame collapsed',400),
            image('walk','scene','Person pushing a stroller, with a dog walking alongside',900),
        ])
        for yt in (True,False):
            plan=reels.plan(product,True,yt,'',style='camp')
            self.assertEqual([item['file'] for item,*_ in plan[1:3]],
                             ['frame','wheel'] if yt else ['wheel','frame'])
            self.assertIn('stroll',plan[0][2])
            if not yt:
                self.assertIn('storage space',plan[-1][3])
        self.assertEqual(reels.feature(product['images'][2],'other')[0],'The canopy')

    def test_missing_and_broken_art_fall_back_without_using_the_sample_bottle(self):
        art=self.root/'openers'
        art.mkdir()
        (art/'cover.jpg').write_bytes(b'\xff\xd8\xffwrong product')
        (art/'drift.jpg').write_bytes(b'\xff\xd8\xffbroken illustration')
        (art/'rocket.jpg').symlink_to(art/'cover.jpg')
        with patch.object(reels,'HERE',self.root),patch.object(reels,'inspect',side_effect=RuntimeError) as check:
            for style in ('drift','camp','rocket','cover'):
                notes=[]
                meta=reels.prepare_opener(None,self.root,style,notes)
                self.assertEqual(meta['background'],'product')
                self.assertEqual(meta['style'],'cover')
                self.assertEqual(bool(notes),style!='cover')
                self.assertFalse((self.root/reels.ART_FILE).exists())
            check.assert_called_once()
            with self.assertRaises(ValueError):
                reels.prepare_opener(None,self.root,'../cover',[])

    def test_cli_passes_choice_and_rejects_restyling_during_a_revision(self):
        args=['start','--out',str(self.root),'--style','dive']
        with patch.object(sys,'argv',args+['--url','https://example.org/items/demo']),\
                patch.object(campaign,'run',return_value=True) as run:
            self.assertEqual(campaign.main(tools=(None,None,{})),0)
            self.assertEqual(run.call_args.kwargs['style'],'dive')
        with patch.object(sys,'argv',args+['--revise',str(self.root/'old')]),\
                patch('sys.stderr'), self.assertRaises(SystemExit):
            campaign.main(tools=(None,None,{}))

    def test_report_captures_art_and_both_channels_receive_its_style(self):
        def clip(_ff,_folder,_p,yt,model,_trends,*,style):
            self.assertFalse(model)
            self.assertEqual(style,'dive')
            return 'YouTube-Shorts.mp4' if yt else 'TikTok.mp4'
        with patch.object(campaign.catalog,'discover',return_value=self.product),\
                patch.object(campaign.signals,'collect',return_value={'items':[]}),\
                patch.object(campaign,'model',return_value='仅实拍'),\
                patch.object(campaign.catalog,'check_url'),patch.object(reels,'inspect'),\
                patch.object(campaign.review,'write'),patch.object(reels,'compose',side_effect=clip) as compose,\
                patch('builtins.print'):
            self.assertTrue(campaign.run('https://example.org/items/demo','US',self.root,
                                         (None,None,{}),style='dive'))
            self.assertEqual(compose.call_count,2)
        report=json.loads((self.root/'report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['style'],'dive')
        art=self.root/reels.ART_FILE
        self.assertEqual(report['opener']['sha256'],hashlib.sha256(art.read_bytes()).hexdigest())
        art.write_bytes(b'\xff\xd8\xffchanged')
        with self.assertRaisesRegex(ValueError,'不一致'):
            revise._assets(self.root,self.root/'edit',self.product,report)

    @unittest.skipUnless(os.getenv('OPS_OUTPUT') and os.getenv('IMAGEIO_FFMPEG_EXE'),
                         'Set OPS_OUTPUT to a modelled campaign and IMAGEIO_FFMPEG_EXE to the encoder')
    def test_real_styled_exports_and_offline_update(self):
        old=Path(os.environ['OPS_OUTPUT']).resolve()
        ff=os.environ['IMAGEIO_FFMPEG_EXE']
        dst=self.root/'campaign'
        edited=self.root/'edited'
        def collect(_url,folder,**_):
            shutil.copytree(old/'images',folder/'images')
            shutil.copyfile(old/'product.json',folder/'product.json')
            return json.loads((folder/'product.json').read_text(encoding='utf-8'))
        def render(_p,folder,_ff,_ensure):
            shutil.copytree(old/'model',folder/'model')
            return ''
        with patch.object(campaign.catalog,'discover',side_effect=collect),\
                patch.object(campaign.signals,'collect',return_value={'items':[]}),\
                patch.object(campaign.catalog,'check_url'),patch.object(campaign,'model',side_effect=render):
            self.assertTrue(campaign.run('https://example.org/items/demo','US',dst,(ff,None,{}),style='drift'))
        # The originally packaged art can be unavailable on the next launch.
        with patch.object(reels,'HERE',self.root/'absent'):
            report=revise.run(dst,edited,'tiktok',(ff,None,{}),hook='Ready to go?')
        self.assertEqual(report['style'],'drift')
        for name in ('opener.jpg','YouTube-Shorts.mp4','YouTube-Shorts-shots.json'):
            self.assertEqual((dst/name).read_bytes(),(edited/name).read_bytes())
        def shots(directory):
            return json.loads((directory/'TikTok-shots.json').read_text(encoding='utf-8'))
        before,after=shots(dst),shots(edited)
        self.assertEqual(before[0]['opener'],after[0]['opener'])
        self.assertEqual(before[1:],after[1:])
        self.assertEqual(after[0]['headline'],'Ready to go?')
        for folder in (dst,edited):
            data=subprocess.run([ff,'-nostdin','-i',str(folder/'TikTok.mp4'),'-f','null','-'],
                                check=True,capture_output=True,text=True).stderr
            self.assertNotIn('Audio:',data)
            self.assertIn('720x1280',data)
            self.assertRegex(data,r'frame=\s*'+str(round(after[-1]['end']*reels.FPS))+r'\s')


if __name__=='__main__':
    unittest.main()
