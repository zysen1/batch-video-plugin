"""Offline campaign copy tests. No online accounts, model or browser required."""
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

if __package__:
    from . import market_pack as pack
else:
    import market_pack as pack


PRODUCT = dict(name='Desk fan', color='Ink', dimensions='15 × 12 cm')
CAMPAIGN = dict(hook='What sits next to your keyboard?', headline='At your desk',
                subline='This fan has an angled base.', cta='Which angle would you test first?')
LISTING = dict(title='Desk fan with angled base', bullets=['An angled base', 'Ink finish'],
               description='See the angled base from the side.', keywords=['desk fan', 'angled base'],
               tiktok='Where would you put yours?', youtube='See the base from three angles.',
               instagram='Which angle should we photograph next?')


class Editor(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.fields = {}
        self.ids = []
        self.active = None
        self.links = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'textarea':
            self.active = attrs['id'].removeprefix('copy-')
            self.fields[self.active] = ''
        if tag == 'a':
            self.links.append(attrs['href'])

    def handle_data(self, data):
        if self.active:
            self.fields[self.active] += data

    def handle_endtag(self, tag):
        if tag == 'textarea':
            self.active = None


class MarketPackTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'market'

    def write(self, product=PRODUCT, campaign=CAMPAIGN, report=None, market='US'):
        info = pack.write(self.out, product, report or {}, campaign, market)
        self.assertEqual(info, {'marketPack':'上架与发布.html', 'marketCopy':'上架与发布.txt'})
        self.page = (self.out / info['marketPack']).read_text(encoding='utf-8')
        self.words = (self.out / info['marketCopy']).read_text(encoding='utf-8')
        self.editor = Editor(self.page)
        self.assertEqual(len(self.editor.ids), len(set(self.editor.ids)))
        self.assertEqual(self.page.count('<script>'), 1)
        self.assertIn("default-src 'none'", self.page)
        self.assertNotIn('fetch(', self.page)
        self.assertNotIn('innerHTML', self.page)
        self.assertEqual(len(self.editor.fields), 9)
        for text in self.editor.fields.values():
            if text:
                self.assertIn(text, self.words)
        return self.editor.fields

    def test_normalize(self):
        self.assertEqual(pack.normalize_listing(None), {})
        self.assertEqual(pack.normalize_listing({'title':'', 'bullets':[], 'keywords':[' ink ', 'Ink', '', 'Blue']}),
                         {'keywords':['ink', 'Blue']})
        self.assertEqual(pack.normalize_listing(LISTING), LISTING)
        for key, limit in pack.LIMITS.items():
            with self.assertRaises(ValueError):
                pack.normalize_listing({key: 'a'*(limit+1)})
        for raw in [[], {'bad':''}, {'title':12}, {'bullets':'fact'}, {'keywords':[{}]},
                    {'bullets':['x']*6}, {'keywords':['x']*13}, {'bullets':['a'*241]}, {'keywords':['x'*61]},
                    {'title':'<script>'}, {'description':'token=private'}, {'youtube':'https://example.org'},
                    {'tiktok':'=1+1'}, {'instagram':'mail@example.org'}, {'bullets':['x\ny']}]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                pack.normalize_listing(raw)

    def test_targeted_listing_precedes_fallback_and_keeps_channels_separate(self):
        fields = self.write(campaign={**CAMPAIGN, 'listing': LISTING})
        for key in ['title', 'tiktok', 'youtube', 'instagram', 'description']:
            self.assertEqual(fields[key], LISTING[key])
        self.assertEqual(fields['keywords'], 'desk fan, angled base')
        self.assertEqual(fields['bullets'].splitlines(), LISTING['bullets'])
        self.assertNotIn('搜索词留空', self.words)
        self.assertEqual([x for x in self.editor.links if not x.startswith('#')], [])

    def test_variant_data_without_performance_claims(self):
        fields = self.write(product={**PRODUCT, 'concept':True, 'url':'https://example.org/private?token=secret'}, market='GB')
        self.assertIn('Colour · Ink', fields['bullets'])
        self.assertIn('15 × 12 cm', fields['description'])
        self.assertIn('概念样机', self.words)
        self.assertNotIn('secret', self.page + self.words)
        self.assertNotIn('guaranteed', self.words)
        self.assertIn(CAMPAIGN['hook'], fields['tiktok'])
        self.assertIn(CAMPAIGN['cta'], fields['youtube'])
        self.assertIn(CAMPAIGN['headline'], fields['instagram'])
        self.assertEqual(len({fields[x] for x in ('tiktok','youtube','instagram')}), 3)

    def test_name_only_leaves_unknown_attributes_blank(self):
        fields = self.write({'name':'Travel mug'}, {})
        for key in ('bullets','description','keywords'):
            self.assertEqual(fields[key], '')
        self.assertIn('补充至少一项', self.words)
        self.assertNotIn('stainless', self.words)
        self.assertEqual(len({fields[x] for x in ('tiktok','youtube','instagram')}), 3)

    def test_explicit_language_overrides_market_for_editor_and_drafts(self):
        for code,market,label,line in [('es','US','西班牙语','Una vista de cerca.'),
                                      ('de','US','德语','Ein kurzer Blick.'),
                                      ('en','DE','英文','A closer look.')]:
            self.out = self.root/code
            brief = dict(language=code, hook=line, subline=line, headline=line, cta=line,
                         listing=dict(instagram='Custom'))
            fields = self.write(product={**PRODUCT,'simulation':True}, campaign=brief, market=market)
            self.assertEqual(self.page.count('lang="'+code+'"'),9)
            self.assertIn(label,self.words)
            self.assertIn('模拟画面',self.words)
            self.assertEqual(fields['instagram'],'Custom')
            for key in ['description','tiktok','youtube']:
                self.assertIn(line,fields[key])
            if code!='en':
                self.assertNotIn('Color · Ink',self.words)
                self.assertIn(label+'待本地化',self.words)

    def test_missing_local_language_copy_stays_marked(self):
        fields = self.write(campaign={**CAMPAIGN,'listing':{'title':'卓上ファン','bullets':['角度付きの台座']}}, market='JP')
        self.assertIn('日语待本地化', self.words)
        self.assertEqual(fields['title'], '卓上ファン')
        self.assertEqual(fields['bullets'], '角度付きの台座')
        self.assertEqual(fields['tiktok'], '')
        self.assertNotIn(CAMPAIGN['hook'], self.words)
        self.out = self.root / 'de'
        fields = self.write(campaign={'listing':{'title':'Lüfter für Büros'}}, market='DE')
        self.assertIn('德语待本地化', self.words)
        self.assertEqual(fields['title'], 'Lüfter für Büros')

    def test_no_unsafe_markup_or_hidden_remote_assets(self):
        self.out.mkdir()
        (self.out / 'TikTok.mp4').write_bytes(b'test video')
        (self.out / 'YouTube.mp4').symlink_to(self.out / 'TikTok.mp4')
        (self.out / 'Campaign-4x5.jpg').write_bytes(b'test image')
        fields = self.write({'name':'</textarea><script>alert(1)</script>', 'color':'unknown'},
                            {'listing':{'title':'Salt & Pepper', 'description':'100% guaranteed.'}},
                            {'clips':{'youtube':'YouTube.mp4','tiktok':'TikTok.mp4'},
                             'posters':{'4:5':'Campaign-4x5.jpg','9:16':'../banner.jpg'}})
        self.assertIn('删去无法证实的承诺', self.page)
        self.assertNotIn('alert(1)', self.page)
        self.assertEqual(fields['title'],'Salt & Pepper')
        self.assertEqual([x for x in self.editor.links if not x.startswith('#')], ['TikTok.mp4', 'Campaign-4x5.jpg'])

    def test_refuses_to_overwrite_either_file(self):
        self.out.mkdir()
        untouched = self.out / pack.TEXT
        untouched.write_text('existing draft')
        with self.assertRaises(ValueError):
            pack.write(self.out, PRODUCT, {}, CAMPAIGN, 'US')
        self.assertEqual(untouched.read_text(), 'existing draft')
        self.assertFalse((self.out / pack.PAGE).exists())
        untouched.unlink()
        (self.out / pack.PAGE).symlink_to(self.root / 'absent')
        with self.assertRaises(ValueError):
            pack.write(self.out, PRODUCT, {}, CAMPAIGN, 'US')
        self.assertFalse((self.root / 'absent').exists())


if __name__ == '__main__':
    unittest.main()
