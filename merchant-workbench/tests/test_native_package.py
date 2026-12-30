"""Regression coverage for the home and studio a merchant actually imports."""
from pathlib import Path
import json
import re
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from doubao import package


class HomepageTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out=Path(temp.name)
        self.html=self.out/'index.html'
        self.js=self.out/'desk.js'
        self.html.write_text('<script src="./desk.js"></script>',encoding='utf-8')
        self.js.write_text('const protocol="ui/initialize";',encoding='utf-8')

    def test_one_script_and_optional_stylesheet(self):
        self.assertEqual(len(package.frontend(self.out)),2)
        self.html.write_text('<link rel="stylesheet" href="./base.css"><script defer src="desk.js"></script>')
        css=self.out/'base.css'
        css.write_text('body { background-image: url("data:image/png;base64,AA==") }')
        self.assertEqual(len(package.frontend(self.out)),3)
        for rule in ('body { background: url("./missing.png") }','@import "missing.css";'):
            css.write_text(rule)
            with self.assertRaises(ValueError):
                package.frontend(self.out)

    def test_missing_mcp_and_invalid_paths_rejected(self):
        for src in ('https://example.org/x.js','../desk.js','/desk.js','./missing.js','desk.js?stale=1'):
            self.html.write_text(f'<script src="{src}"></script>')
            with self.subTest(src=src), self.assertRaises(ValueError):
                package.frontend(self.out)
        self.html.write_text('<script src="./desk.js"></script>')
        self.js.write_text('window.ready=true')
        with self.assertRaisesRegex(ValueError,'MCP Apps'):
            package.frontend(self.out)

    def test_budget_blocks_old_media_bundle(self):
        (self.out/'base.css').write_text('')
        (self.out/'extra.js').write_text('')
        with self.assertRaisesRegex(ValueError,'最多'):
            package.frontend(self.out)
        (self.out/'extra.js').unlink()
        self.js.write_bytes(b'ui/initialize'+b' '*1_600_000)
        with self.assertRaisesRegex(ValueError,'预算'):
            package.frontend(self.out)

    def test_overlay_stays_separate_and_works_without_web(self):
        with patch.object(package,'update_shared'), patch.object(package,'put') as put:
            overlay,_=package.prepare(True,self.out/'missing',overlay=True)
            put.assert_not_called()
        standard=json.loads((package.BENCH/'plugin.json').read_text(encoding='utf-8'))
        fallback=json.loads(overlay[Path('plugin.json')])
        self.assertEqual(fallback['name'],standard['name']+'-overlay')
        self.assertIn('兼容版',fallback['extensions']['com.doubao']['displayName']['zh'])
        config=json.loads(overlay[package.MANIFEST])['reconfig']
        self.assertEqual(set(config['home']),{'mode','welcome'})
        self.assertEqual(config['home']['mode'],'overlay')
        self.assertIn('商品链接',config['home']['welcome']['title'])
        self.assertFalse(any(p.is_relative_to(package.WEB) for p in overlay))
        self.assertEqual(len(config['recommendations']['persistent']),2)
        self.assertIn(Path('skills')/package.STUDIO_INSTALL/'scripts/revise.py',overlay)


class NativePackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root=Path(__file__).resolve().parents[1]
        cls.archive=ZipFile(cls.root/'交付'/'跨境电商海外营销工作台.zip')
        cls.addClassCleanup(cls.archive.close)
        cls.config=json.loads(cls.archive.read('com.doubao/workbench/manifest.json'))
        cls.version=json.loads(cls.archive.read('plugin.json'))['version']
        cls.actions=cls.config['reconfig']['recommendations']['persistent']

    def test_lightweight_takeover_opens_full_conversation(self):
        home=self.config['reconfig']['home']
        self.assertEqual(home['mode'],'takeover')
        self.assertEqual(home['conversationOpenMode'],'conversation-page')
        self.assertEqual(home['entrypoint']['type'],'global')
        target=home['entrypoint']['target']
        self.assertEqual(target['type'],'html')
        self.assertEqual(target['html']['path'],'web/index.html')
        self.assertEqual(target['html']['permissions'],{'clipboardWrite':{}})
        self.assertFalse(target['html'].get('startupCalls'))
        prefix='com.doubao/workbench/web/'
        files={n[len(prefix):]:self.archive.read(n) for n in self.archive.namelist() if n.startswith(prefix)}
        self.assertEqual(set(files),{'index.html'})
        self.assertLessEqual(sum(map(len,files.values())),1_300_000)
        self.assertIn(b'ui/initialize',files['index.html'])
        html=files['index.html'].decode()
        for label in ('更多工具','灵感库','水壶样片','自动剪片'):
            self.assertNotIn(label,html)
        for label in ('添加商品素材','客户开发','只查热点','上架文案','--assets'):
            self.assertIn(label,html)
        self.assertIn(b'ui/notifications/initialized',files['index.html'])
        parser=package.Resources()
        parser.feed(files['index.html'].decode('utf-8'))
        parser.close()
        self.assertEqual(parser.scripts,[])
        for path in parser.paths:
            self.assertIn(Path(path).as_posix(),files)
        self.assertLess(len(self.archive.read('com.doubao/workbench/manifest.json')),65536)

    def test_every_recommendation_selects_an_installed_skill(self):
        self.assertEqual(len(self.actions),2)
        self.assertEqual([a['text'] for a in self.actions[:2]],['热门营销','客户开发'])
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
        for f in ('runtime.py','catalog.py','reels.py','motion.py','link_campaign.py','channels.py','review.py',
                  'revise.py','signals.py','creatives.py','playbooks.py','prospects.py','market_pack.py','local_assets.py','listing_task.py','start.sh','start.ps1','components.json','shape.py','jetfan.py'):
            kind='blender' if f in ('shape.py','jetfan.py') else 'production'
            self.assertEqual((self.root/kind/f).read_bytes(),self.archive.read(folder+f),f)
        for name in self.archive.namelist():
            if name.endswith(('SKILL.md','manifest.json')):
                names=set(re.findall(r'spotdesk-product-studio(?:-\d+)?',self.archive.read(name).decode()))
                self.assertFalse(names-{skill},name)
        self.assertEqual(sum(n.endswith('/SKILL.md') for n in self.archive.namelist()),2)
        other='spotdesk-acquisition-'+self.version.replace('.','')
        self.assertEqual(self.actions[1]['action']['target']['name'],other)
        self.assertIn(other,self.config['additionalContext'])
        for f in ('catalog.py','runtime.py','start.sh','start.ps1','components.json','prospects.py'):
            self.assertEqual((self.root/'production'/f).read_bytes(),self.archive.read('skills/'+other+'/scripts/'+f),f)
        self.assertIn('--prospects',self.archive.read(folder+'contacts.md').decode())
        self.assertIsNone(self.archive.testzip())

    def test_approved_recovery_copy_matches_every_production_file(self):
        import hashlib
        ctx=self.config['additionalContext']
        self.assertRegex(ctx,r'https://raw\.githubusercontent\.com/zysen1/batch-video-plugin/[0-9a-f]{40}/merchant-workbench/doubao/studio-runtime\.zip ')
        path=self.root/'doubao'/'studio-runtime.zip'
        self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(),ctx)
        self.assertIn('权限拒绝',ctx)
        key=self.actions[0]['action']['target']['name']
        prefix='skills/'+key+'/'
        files={name[len(prefix):]:self.archive.read(name) for name in self.archive.namelist() if name.startswith(prefix)}
        files['SKILL.md']=files['SKILL.md'].replace(key.encode(), b'spotdesk-product-studio')
        with ZipFile(path) as runtime:
            self.assertEqual(len(files),len(runtime.namelist()))
            self.assertEqual(set(files),set(runtime.namelist()))
            for name,data in files.items():
                self.assertEqual(runtime.read(name),data,name)
