"""Synthetic references only. These tests never search for or resolve any post."""
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import playbooks
else:
    import playbooks


TODAY = date(2026, 12, 25)
VIDEO = 'https://www.youtube.com/shorts/Zc13_wxYW01'
BASE = dict(product='Trail kit', market='US', days=7, method='auto')


def example(**fields):
    values = dict(title='The first step', platform='YouTube Shorts', url=VIDEO,
                  date=TODAY.isoformat(), metric='25,300 views',
                  reason='同一个动作先展示全景，再放大手部细节。', method='scene')
    return {**values, **fields}


def analyze(*rows, **values):
    return playbooks.analyze({**BASE, 'examples': list(rows), **values}, TODAY)


class PlaybooksTest(unittest.TestCase):
    def test_only_post_metrics_imported_without_cross_platform_ranking(self):
        rows = [
            example(platform='TikTok', url='https://www.tiktok.com/@team/video/7130000123456789012?lang=en',
                    metric='21 comments', method='problem'),
            example(platform='Instagram Reels', url='https://instagram.com/reel/Mat8_wo3/?igsh=tracking',
                    metric='1.8M plays'),
            example(metric='播放量：2.5 万', method='demo'),
            example(platform='Instagram', url='https://www.instagram.com/p/First8eW3/', metric=''),
        ]
        result = analyze(*rows)
        brief = result['campaign']
        self.assertEqual(brief['method'], 'problem')
        self.assertEqual([e['metric'] for e in brief['examples']], [r['metric'] for r in rows[:3]])
        self.assertEqual(set(brief), {'method', 'hook', 'cta', 'headline', 'subline', 'examples'})
        self.assertEqual(set(brief['examples'][0]), {'title', 'url', 'platform', 'date', 'metric', 'reason'})
        html = playbooks.page(result)
        self.assertIn('原帖信号 · 3', html)
        self.assertIn('待验证的参考 · 1', html)
        self.assertIn('未联网核对原文', html)
        self.assertNotIn('?igsh', html)
        self.assertNotIn('?lang=', html)
        self.assertIn('href="' + VIDEO + '"', html)

    def test_rejects_advertising_price_forecasts_news_and_unqualified_numbers(self):
        for metric in ['', None, 3000, '12345', '2026', '0 views', '-2 likes', '5.25 views',
                       '4.5% CTR', '$35', '12k followers', 'Views: 1M estimated',
                       '3 clicks in 24 hours', 'ranked #4', '2,50 views', 'not 74 likes', '在投 7 天']:
            with self.subTest(metric=metric):
                result = analyze(example(metric=metric))
                self.assertEqual(result['campaign']['examples'], [])
                self.assertTrue(result['rows'][0]['issue'])
        for row in [example(title='News report'), example(reason='投放中的广告'),
                    example(title='Sponsored post'), example(reason=''), example(method='auto')]:
            self.assertFalse(analyze(row)['campaign']['examples'])

    def test_counter_languages(self):
        for metric in ['2.1K views', '1,250 likes', '1.3 万次播放', '评论 32', '22 个赞',
                       'Aufrufe: 1200', '123回視聴', '1.2万回再生', '1 share', 'Likes: 79']:
            with self.subTest(metric=metric):
                self.assertEqual(analyze(example(metric=metric))['campaign']['examples'][0]['metric'], metric)

    def test_date_is_inclusive_local_calendar_not_future(self):
        for days in (7, 30, 90):
            for age, allowed in [(-1, False), (0, True), (days-1, True), (days, False)]:
                row = example(date=(TODAY-timedelta(days=age)).isoformat())
                self.assertEqual(bool(analyze(row, days=days)['campaign']['examples']), allowed)
        for value in ['', '2026-02-30', '2 days ago', None, '20261224', '2026-12-24T10:03']:
            self.assertFalse(analyze(example(date=value))['rows'])

    def test_dedup_by_post_id_and_demote_disagreement(self):
        result = analyze(example(), example(url='https://youtu.be/Zc13_wxYW01?si=ref'),
                         example(url='https://m.youtube.com/watch?v=Zc13_wxYW01&t=10#comments'))
        self.assertEqual(len(result['campaign']['examples']), 1)
        self.assertEqual(result['rejected']['重复原帖'], 2)
        self.assertFalse(analyze(example(), example(title='Sponsored post'))['campaign']['examples'])
        for changed in [example(metric='31 likes'), example(date='2026-12-20')]:
            conflict = analyze(example(), changed, example())
            self.assertEqual(conflict['campaign']['examples'], [])
            self.assertIn('不一致', conflict['rows'][0]['issue'])

    def test_rejects_wrong_platform_redirects_private_links_and_bad_rows(self):
        urls = ['http://youtu.be/Zc13_wxYW01', 'https://youtube.com.evil.invalid/shorts/Zc13_wxYW01',
                'https://user:secret@youtube.com/shorts/Zc13_wxYW01', 'https://127.0.0.1/news',
                'https://youtube.com/watch?v=Zc13_wxYW01&v=Zc13_wxYW02',
                'https://www.youtube.com/redirect?q=Zc13_wxYW01', 'https://instagram.com/reel/Mat8_wo3/',
                'https://www.youtube.com/@team', 'https://[bad', 'javascript:alert(1)', VIDEO + '?token=secret']
        result = analyze(None, {}, example(title='<script>'), example(platform='News'),
                         *[example(url=url) for url in urls])
        self.assertFalse(result['rows'])
        self.assertEqual(sum(result['rejected'].values()), len(urls)+4)
        self.assertNotIn('token=secret', playbooks.page(result))

    def test_offline_fallback_clarifies_no_evidence(self):
        result = analyze()
        self.assertEqual(result['campaign']['method'], 'demo')
        self.assertEqual(result['campaign']['examples'], [])
        self.assertIn('尚无热度依据', playbooks.page(result))
        result = analyze(example(metric=''), method='scene', hook='Try the trail.')
        self.assertEqual(result['campaign']['method'], 'scene')
        self.assertEqual(result['campaign']['hook'], 'Try the trail.')
        self.assertNotIn('<script', playbooks.page(result))
        self.assertIn('A &amp; B', playbooks.page(analyze(product='A & B')))

    def test_copy_limits_and_bad_input(self):
        for field, size in playbooks.LIMITS.items():
            self.assertEqual(analyze(**{field: 'a'*size})['campaign'][field], 'a'*size)
            for value in ('a'*(size+1), '@brand', 'Hi\nthere', 'mailto:a@b.c', 'https://example.org',
                          'token=anything', '中文', '<script>', '=SUM(1)', 1):
                with self.assertRaises(ValueError):
                    analyze(**{field: value})
        for values in [dict(days=1), dict(days=7.0), dict(market='CA'), dict(method='other'),
                       dict(product=''), dict(examples={}), dict(examples=[example()]*101)]:
            with self.assertRaises(ValueError):
                analyze(**values)

    def test_only_eight_examples_are_passed_on(self):
        rows = [example(url=f'https://youtu.be/AbcDef{n:05d}') for n in range(10)]
        result = analyze(*rows)
        self.assertEqual(len(result['campaign']['examples']), 8)
        self.assertEqual(len(result['rows']), 10)

    def test_selected_platforms_and_product_search_are_offline_and_scoped(self):
        self.assertEqual(analyze()['platforms'], ['TikTok','YouTube','Instagram'])
        test = analyze(example(),platforms=['Pinterest','Reddit','Facebook'],product='迷你吹尘器',
                       searchTerm='Air & Dust + jet')
        self.assertEqual(test['rejected']['未选择的平台'],1)
        html = playbooks.page(test)
        self.assertNotIn(VIDEO,html)
        self.assertNotIn('youtube.com',html)
        for name in test['platforms']:
            self.assertIn(playbooks.SEARCH[name]+'Air%20%26%20Dust%20%2B%20jet',html)
            self.assertIn(playbooks.TESTS[name].format('迷你吹尘器'),html)
        self.assertEqual(html.count('搜索 '+test['platforms'][0]+' ↗'),1)
        plain = playbooks.page(analyze(product='A & B',platforms=['YouTube Shorts','YouTube']))
        self.assertEqual(plain.count('search_query=A%20%26%20B'),1)
        for bad in ([],None,'YouTube',['eBay'],['TikTok']*7, [None], [{}]):
            with self.assertRaises(ValueError):
                analyze(platforms=bad)
        for term in ('中文','A\nB','https://bad.example','a@b.co','<script>','a'*121,{}):
            with self.assertRaises(ValueError):
                analyze(searchTerm=term)

    def test_new_platform_direct_links_and_public_counters(self):
        rows = [
            ('Facebook','https://m.facebook.com/Acme.Trade/posts/pfbidABCdef123456?fbclid=track','2.2K reactions'),
            ('Facebook','https://www.facebook.com/reel/1234567890123456/','55,123 views'),
            ('Facebook','https://facebook.com/Acme/videos/1234567','21 shares'),
            ('Facebook','https://www.facebook.com/watch/?v=99887766','61 likes'),
            ('Facebook','https://facebook.com/story.php?story_fbid=99887777&id=1234567','93 comments'),
            ('Pinterest','https://www.pinterest.co.uk/pin/acme-tools--1234567890/?source=track','1.3 万次收藏'),
            ('Reddit','https://old.reddit.com/r/tools/comments/1abc123/useful_tips/?ref=track','120 upvotes'),
            ('Reddit','https://www.reddit.com/r/DIY/comments/abcdzy/','54 points'),
        ]
        result = analyze(*(example(platform=p,url=u,metric=m) for p,u,m in rows),
                         platforms=list(playbooks.SEARCH),observedOn=TODAY.isoformat())
        self.assertEqual(len(result['campaign']['examples']),8)
        html = playbooks.page(result)
        self.assertNotIn('track',html)
        self.assertIn('https://www.pinterest.com/pin/1234567890/',html)
        self.assertIn('https://www.reddit.com/r/tools/comments/1abc123/',html)
        self.assertIn('permalink.php?story_fbid=99887777&amp;id=1234567',html)
        for item in result['campaign']['examples']:
            self.assertTrue(playbooks.review({**item,'method':'scene'},TODAY,TODAY)[0])
        for platform,url,invalid in [
                ('Facebook',rows[0][1],'134 points'),('Pinterest',rows[5][1],'12 upvotes'),
                ('Reddit',rows[6][1],'78 views'),('YouTube',VIDEO,'12 repins')]:
            self.assertFalse(analyze(example(platform=platform,url=url,metric=invalid),
                                     platforms=[platform])['campaign']['examples'])

    def test_rejects_redirects_group_posts_hostname_tricks_and_deep_comments(self):
        for name,urls in {
            'Facebook': ['facebook.com/share/r/abc123/','www.facebook.com/groups/12345/posts/67890',
                         'facebook.com.evil/reel/123456', 'facebook.com/watch?v=11111&v=22222',
                         'facebook.com/profile.php?id=123456', 'facebook.com/../posts/1234567'],
            'Pinterest': ['pin.it/Abc123','www.pinterest.com/pin/123456/related/',
                          'pinterest.com@malicious.invalid/pin/1234567','pinterest.com/search/pins/?q=1'],
            'Reddit': ['redd.it/1abc123','www.reddit.com/r/tools/comments/1abc123/thread/xyz123',
                       'reddit.com/r/tools/','reddit.com.evil/r/tools/comments/1abc123/',
                       'reddit.com/r/tools/comments/1abc123/?auth=private'],
        }.items():
            for url in urls:
                with self.subTest(url=url):
                    self.assertIsNone(playbooks.original('https://'+url,name))

    def test_order_by_comparable_counts_keeps_editorial_sequence_and_ties(self):
        all_rows = [example(url=f'https://youtube.com/shorts/AbcDef{i:05d}',title='clip '+str(i),
                            metric=metric,action='拍摄握柄与短吹嘴的衔接，引导买家核对尺寸。')
                    for i,metric in enumerate(['900 views','1.1 万次观看','11K views','1,100 views','9M likes'])]
        result = analyze(*all_rows,example(url='https://youtu.be/AbcDef11111',metric='100M views'),
                         observedOn='2026-12-25')
        groups,singles,pending = playbooks.comparisons(result['rows'])
        self.assertEqual((len(groups),len(singles),len(pending)),(1,2,0))
        sample = groups[('YouTube Shorts','观看',TODAY)]
        self.assertEqual([e['count'][1] for e in sample],[11000,11000,1100,900])
        html = playbooks.page(result)
        self.assertIn('仅比较本组 4 条原帖',html)
        self.assertIn('拍摄握柄与短吹嘴',html)
        self.assertEqual(html.count('<span class="place">1</span>'),2)
        self.assertIn('<span class="place">3</span>',html)
        self.assertLess(html.index('clip 3'),html.index('clip 0'))
        self.assertEqual(result['campaign']['examples'][0]['title'],'clip 0')
        self.assertNotIn('observedOn',json.dumps(result['campaign']))
        self.assertNotIn('action',json.dumps(result['campaign']))

    def test_observation_day_advertising_and_unsupported_comparisons(self):
        first = example(date='2026-12-20')
        second = example(date='2026-12-20',url=VIDEO[:-1]+'2')
        for override in [dict(observedOn='2026-12-24'),dict(observedOn=''),dict(metric='16 plays')]:
            result = analyze(first,{**second,**override},observedOn='2026-12-25')
            self.assertEqual(len(result['campaign']['examples']),2)
            self.assertFalse(playbooks.comparisons(result['rows'])[0])
        self.assertFalse(playbooks.comparisons(analyze(first,second)['rows'])[0])
        for extra in [dict(observedOn='2026-12-19'),dict(observedOn='2026-12-26'),dict(observedOn='yesterday'),
                      dict(isAd=True),dict(reason='媒体报道'),dict(reason='Promoted')]:
            result = analyze({**first,**extra})
            self.assertFalse(result['campaign']['examples'])
            self.assertTrue(result['rows'][0]['issue'])
        self.assertFalse(analyze(first,{**first,'observedOn':'2026-12-25'})['campaign']['examples'])

    def test_counter_scales_do_not_confuse_rounding_or_vote_types(self):
        for metric,total in [('2.12M views',2120000),('1B views',1000000000),('1.5亿次观看',150000000),
                             ('119,105 views',119105),('回再生: 2.3万',23000),('1.2 萬次播放',12000)]:
            self.assertEqual(playbooks.counter(metric,'YouTube')[1],total)
        self.assertNotEqual(playbooks.counter('5 votes','Reddit'),playbooks.counter('5 upvotes','Reddit'))
        self.assertNotEqual(playbooks.counter('5 points','Reddit'),playbooks.counter('5 upvotes','Reddit'))

    def test_cli_outputs_fresh_directory_without_network(self):
        with TemporaryDirectory() as folder, patch('socket.getaddrinfo', side_effect=AssertionError):
            source = Path(folder)/'brief.json'
            out = Path(folder)/'project'
            args = ['--input', str(source), '--out', str(out)]
            source.write_text('not json')
            with self.assertRaises(ValueError):
                playbooks.main(args)
            self.assertFalse(out.exists())
            source.write_text('{"market":"US","product":"A","product":"B"}')
            with self.assertRaises(ValueError):
                playbooks.main(args)
            source.write_text(json.dumps({**BASE, 'examples': [example(metric='')]}), encoding='utf-8-sig')
            with patch.object(playbooks, 'datetime') as clock:
                clock.now.return_value.date.return_value = TODAY
                result = playbooks.main(args)
            self.assertTrue(result['ok'])
            self.assertEqual((result['signals'], result['references'], result['excluded']), (0, 1, 0))
            self.assertEqual({p.name for p in out.iterdir()}, {'海外营销案例.html', 'campaign.json', '商品改进清单.csv'})
            self.assertEqual(json.loads((out/'campaign.json').read_text())['examples'], [])
            with self.assertRaises(ValueError):
                playbooks.main(args)


if __name__ == '__main__':
    unittest.main()

class FeedbackTests(unittest.TestCase):
    def test_feedback_is_independent_of_marketing_claims(self):
        from production import creatives
        row=dict(type='question',date=TODAY.isoformat(),url=VIDEO,product='Tool',problem='Noise?',
                 improvement='Test at two speeds',validation='Same distance, same room')
        samples=[row,row,dict(row,url='https://localhost/path'),dict(row,date='2020-01-01'),
                 dict(row,url='https://example.org/article',problem='=fake'),
                 dict(row,url='https://example.org/alt',type='review',problem='Too loud')]
        result=analyze(feedback=samples,language='es',hook='¿Dónde se acumula el polvo?')
        self.assertEqual([r[0] for r in result['feedback']],['使用差评','购买疑问'])
        self.assertIn('Noise?',playbooks.page(result))
        self.assertNotIn('Noise?',str(result['campaign']))
        self.assertEqual(creatives.validate(result['campaign'])['language'],'es')
        self.assertEqual(analyze(language='de')['campaign']['headline'],'Aus der Nähe')
        with self.assertRaises(ValueError):
            analyze(language='other')
