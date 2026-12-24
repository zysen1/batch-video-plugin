"""Offline RSS filters; never fetch external sources in unit tests."""
import datetime as dt
from email.utils import format_datetime
from unittest import TestCase, main, mock
from urllib.parse import unquote_plus
from xml.etree import ElementTree as ET

if __package__:
    from . import signals
else:
    import signals


def rss(rows):
    feed = ET.Element('rss')
    for title, date, url, publisher in rows:
        item = ET.SubElement(feed,'item')
        for tag, text in [('title',title),('pubDate',format_datetime(date)),
                          ('link',url),('source',publisher)]:
            ET.SubElement(item,tag).text = text
    return feed


class SignalsTest(TestCase):
    def test_backpack_evidence_with_time_and_source(self):
        now = dt.datetime.now(dt.timezone.utc)
        rows = [
            ('How to pack a travel backpack - Desk',now,'https://example.org/day','Desk'),
            ('Choosing a laptop backpack',now,'https://example.org/bag','Magazine'),
            ('Packing tips',now,'https://example.org/old',''),
            ('An older backpack',now-dt.timedelta(hours=73),'https://example.org/sale','Desk'),
            ('A backpack of the future',now+dt.timedelta(hours=1),'https://example.org/future','Desk'),
            ('Backpack recall',now,'https://example.org/recall','Desk'),
            ('Backpack sale with 50% off',now,'https://example.org/sale','Desk'),
            ('A backpack',now,'javascript:alert(1)','Desk'),
        ]
        items=list(signals._candidates(rss(rows),'Google News US #1','backpack','US',now))
        self.assertEqual(len(items),2)
        self.assertEqual(items[0][1]['angle'],'PACK FOR A TRIP')
        self.assertEqual(items[0][1]['title'],'How to pack a travel backpack')
        self.assertEqual(items[1][1]['angle'],'OFFICE RUN')
        self.assertIn('Desk',items[0][1]['source'])

    def test_keyword_never_transmits_product_or_personal_data(self):
        term=signals._topic('Internal Project 340 – travel mug - alice@example.org')
        self.assertEqual(term,'travel mug')
        queries = list(signals._sources('other','US',term))
        self.assertIn('travel mug',unquote_plus(queries[0][1]))
        self.assertNotRegex(str(queries),r'Internal|340|alice|project|example')
        self.assertTrue(signals._idea('other','A travel mug for a day out',term))
        self.assertFalse(signals._idea('other','The best travel news',term))

    def test_infer_activity_from_independent_alt_labels(self):
        data = {'name':'SECRET-123', 'category':'other',
                'images':[{'alt':'dog in a bicycle trailer'}, {'alt':'bicycle trailer for dogs'}]}
        term = signals.product_hint(data)
        self.assertEqual(term,'dog travel')
        queries = list(signals._sources('other','US',term))
        self.assertNotIn('SECRET',str(queries))
        self.assertTrue(signals._idea('other','Winter pet travel tips',term))
        self.assertFalse(signals._idea('other','Pet travel emergency',term))
        data['images']=[{'alt':'tripod accessory'}]
        self.assertEqual(signals.product_hint(data),'')
        data['name']='Carbon bike rack'
        self.assertEqual(signals.product_hint(data),'bike rack')

    def test_unknown_category_no_results_and_offline(self):
        with mock.patch.object(signals,'_read',side_effect=OSError('private')):
            result=signals.collect('backpack','US')
            self.assertEqual(result['items'],[])
            self.assertTrue(result['errors'])
            self.assertNotIn('private',str(result))
        with mock.patch.object(signals,'_read') as read:
            self.assertFalse(signals.collect('other','US','Internal code 23')['items'])
            self.assertFalse(signals.collect('backpack','xx&unsafe')['items'])
            read.assert_not_called()

    def test_duplicate_headlines_and_non_english_region(self):
        now=dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=30)
        doc=rss([('Rucksack für die Arbeit',now,'https://example.org/work','Lokales')]*2)
        with mock.patch.object(signals,'_read',return_value=doc):
            result=signals.collect('backpack','DE')
        self.assertEqual(len(result['items']),1)
        self.assertIn('DE', result['items'][0]['source'])
        self.assertNotIn('US', result['items'][0]['source'])


if __name__=='__main__':
    main()
