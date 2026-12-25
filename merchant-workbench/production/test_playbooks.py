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
            self.assertEqual({p.name for p in out.iterdir()}, {'海外营销案例.html', 'campaign.json'})
            self.assertEqual(json.loads((out/'campaign.json').read_text())['examples'], [])
            with self.assertRaises(ValueError):
                playbooks.main(args)


if __name__ == '__main__':
    unittest.main()
