"""Regression coverage for the home and studio a merchant actually imports."""
from pathlib import Path
import json
import re
import unittest
from zipfile import ZipFile


class NativePackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).resolve().parents[1]
        cls.archive=ZipFile(cls.root/'交付'/'跨境电商海外营销工作台.zip')
        cls.addClassCleanup(cls.archive.close)
        cls.config=json.loads(cls.archive.read('com.doubao/workbench/manifest.json'))
        cls.version=json.loads(cls.archive.read('plugin.json'))['version']
        cls.actions=cls.config['reconfig']['recommendations']['persistent']

    def test_no_iframe_or_startup_requests(self):
        home=self.config['reconfig']['home']
        self.assertEqual(set(home),{'mode','welcome'})
        self.assertEqual(home['mode'],'overlay')
        self.assertIn('商品链接',home['welcome']['title'])
        self.assertNotIn('先点',home['welcome']['title'])
        self.assertFalse(any('/web/' in f for f in self.archive.namelist()))
        self.assertLess(len(self.archive.read('com.doubao/workbench/manifest.json')),65536)

    def test_every_recommendation_selects_an_installed_skill(self):
        self.assertEqual(len(self.actions),8)
        self.assertEqual([a['text'] for a in self.actions[:2]],['链接出片','今日运营'])
        for action in self.actions:
            name=action['action']['target']['name']
            head=self.archive.read('skills/'+name+'/SKILL.md').decode().split('---',2)[1]
            self.assertIn('name: '+name+'\n',head)
        items=[i['text'] for a in self.actions for i in a.get('items',[])]
        self.assertIn('修改上一版',items)
        self.assertIn('用这版排七天',items)

    def test_assembled_skill_matches_production_and_client(self):
        skill='spotdesk-product-studio-'+self.version.replace('.','')
        self.assertEqual(self.actions[0]['action']['target']['name'],skill)
        self.assertIn(skill,self.config['additionalContext'])
        self.assertIn('--revise',self.config['additionalContext'])
        self.assertEqual(self.version,json.loads((self.root/'package.json').read_text())['version'])
        folder='skills/'+skill+'/scripts/'
        for f in ('runtime.py','catalog.py','reels.py','link_campaign.py','channels.py','review.py',
                  'revise.py','signals.py','start.sh','start.ps1','components.json','shape.py'):
            kind='blender' if f=='shape.py' else 'production'
            self.assertEqual((self.root/kind/f).read_bytes(),self.archive.read(folder+f),f)
        for name in self.archive.namelist():
            if name.endswith(('SKILL.md','manifest.json')):
                names=set(re.findall(r'spotdesk-product-studio(?:-\d+)?',self.archive.read(name).decode()))
                self.assertFalse(names-{skill},name)
        self.assertIsNone(self.archive.testzip())
