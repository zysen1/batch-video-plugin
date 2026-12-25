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

    def test_gallery_noun_only_leaves_device_as_a_fixed_generic_query(self):
        data={'category':'other','name':'Confidential edition 123',
              'url':'https://store.example.org/SECRET',
              'images':[{'alt':'Front view of a folding stroller, serial ABCD'},
                        {'alt':'Side of a stroller by alice@example.org'},
                        {'alt':'Fitted with an infant car seat'}]}
        hint=signals.product_hint(data)
        self.assertEqual(hint,'stroller')
        with mock.patch.object(signals,'_read',return_value=rss([])) as read:
            out=signals.collect('other','US',hint)
        self.assertEqual(out['items'],[])
        self.assertEqual((out['feedsRead'],out['feedsChecked']),(3,3))
        requests=' '.join(unquote_plus(c.args[0]) for c in read.call_args_list)
        self.assertIn('"stroller"',requests)
        self.assertNotRegex(requests,r'ABCD|123|Confidential|SECRET|store\.example|alice|serial|folding stroller')
        data['images']=[data['images'][0]]*2
        self.assertEqual(signals.product_hint(data),'')
        data['images']=[{'alt':x} for x in ('Side of a stroller','Rear of a pram',
                                             'A tripod near a table','A second tripod')]
        self.assertEqual(signals.product_hint(data),'')

    def test_aliases_and_local_queries_are_category_specific(self):
        for text,term in [('Compact pushchair','stroller'),('Pet stroller','pet stroller'),
                          ('Conical burr grinder','coffee grinder'),('Manual coffee mill','coffee grinder'),
                          ('Kaffeemühle','coffee grinder'),('電動コーヒーミル','coffee grinder'),
                          ('Compact electric kettle','electric kettle'),('Folding e-bike','electric bike')]:
            self.assertEqual(signals._topic(text),term,text)
        for market,term,label in [('DE','stroller','Kinderwagen'),('JP','coffee grinder','コーヒーミル')]:
            urls=list(signals._sources('other',market,term))
            self.assertIn(label,unquote_plus(urls[0][1]))
            self.assertTrue(signals._idea('other',label+' Test',term,market))
        self.assertTrue(signals._idea('other','Burr grinders for a small apartment','coffee grinder'))
        self.assertTrue(signals._idea('other','Tips for grinding coffee at home','coffee grinder'))
        self.assertFalse(signals._idea('other','Grinders for woodworking','coffee grinder'))

    def test_stroller_requires_a_use_case_not_just_a_passing_mention(self):
        idea=lambda title: signals._idea('other',title,'stroller','US')
        for title in ('Strollers and luggage at the airport','Review of a compact pushchair',
                      'Everyday prams to try','Traveling with a baby and the family'):
            self.assertTrue(idea(title),title)
        for title in ('The Stroller, community events this week','Celebrity walks out with a baby stroller',
                      'Compact stroller recall','Travel stroller hit by truck','Pet strollers for travel',
                      'Stolen jogging stroller','Toy doll pram review','Strollers on sale for travel',
                      'Unattended stroller reported at the airport','New airport rules on strollers and travel'):
            self.assertFalse(idea(title),title)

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
