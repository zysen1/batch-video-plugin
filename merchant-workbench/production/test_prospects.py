"""Offline-only acceptance fixtures for the public business contact reader."""
import contextlib
import csv
import io
import html
import re
import shutil
import subprocess
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from email.message import Message

if __package__:
    from . import prospects as p
else:
    import prospects as p


HOME = 'https://www.example.org/'
ROBOTS = HOME+'robots.txt'
FORM = '<form id="contact-us"><input type=email><textarea name=body></textarea></form>'
COMPANY = dict(name='North Ridge', url=HOME, reason='经营旅行装备', opening='Your travel range includes compact tripods.')


def payload(**fields):
    return dict(dict(product='Tripod',brand='Ridge',market='US',pitch='The legs fold for transport.',
                     url='https://manufacturer.example.org/tripod',audience='户外经销商',companies=[COMPANY]),**fields)


class Response(io.BytesIO):
    def __init__(self, content, mime='text/html', status=200):
        super().__init__(content)
        self.headers = Message()
        self.headers['Content-Type'] = mime
        self.status = status

    def getheader(self, key, default=None):
        return self.headers.get(key,default)


class ProspectsTest(unittest.TestCase):
    def setUp(self):
        # Unknown requests, including any accidental live connection, always fail the test.
        for name in ('socket.socket','socket.getaddrinfo'):
            trap = patch(name, side_effect=RuntimeError('offline fixtures only'))
            trap.start()
            self.addCleanup(trap.stop)
        timing = patch.object(p,'INTERVAL',0)
        timing.start()
        self.addCleanup(timing.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dest = Path(self.temp.name)/'out'
        self.net = {ROBOTS:(404,''), HOME:(200,'')}
        self.calls = []

    def respond(self, url, robots, deadline):
        self.calls.append(url)
        result = self.net[url]
        if isinstance(result,Exception):
            raise result
        return result

    def collect(self, data=None):
        with patch.object(p,'request',side_effect=self.respond):
            return p.run(data or payload(), self.dest)

    def test_role_emails_only_and_deduplication(self):
        self.net[HOME] = (200,'''<head><title>sales@example.org</title></head>
          <p>Purchasing&#64;example.org &nbsp; purchasing@example.org</p>
          <a href="mailto:Trade%40example.org?cc=alice@example.org">Contact our trade team</a>
          <a href="mailto:foo.bar@example.org">Personal</a>
          <span>admin@example.org jane.sales@example.org jane+sales@example.org
          trade@another.org careers@example.org privacy@example.org support@example.org
          business@example.org.uk purchasing@example.org.evil sales@gmail.com</span>
          <script>var email='sales@example.org'</script>
          <span hidden>sales@example.org</span><p style="display:none">sales@example.org</p>
          <p aria-hidden="true">sales@example.org</p><!-- sales@example.org -->''')
        report = self.collect(payload(companies=[COMPANY,dict(COMPANY,url='https://example.org/about')]))
        self.assertEqual((report['counts']['total'],report['counts']['duplicates']),(1,1))
        self.assertEqual(report['counts']['addresses'],2)
        row = report['companies'][0]
        self.assertEqual(row['email'],'purchasing@example.org')
        self.assertEqual(row['emails'],[dict(email='purchasing@example.org',role='采购',source=HOME),
                                      dict(email='trade@example.org',role='批发',source=HOME)])
        self.assertEqual(row['status'],'email')
        self.assertEqual(self.calls,[ROBOTS,HOME])
        self.assertFalse(report['sent'])
        self.assertEqual({f.name for f in self.dest.iterdir()},{'客户清单.csv','开发信.md','打开客户.html','report.json'})
        for f in self.dest.iterdir():
            text = f.read_text(encoding='utf-8-sig')
            self.assertNotIn('alice@example.org',text)
            self.assertNotIn('sales@example.org',text)
            self.assertIn('purchasing@example.org',text)

    def test_contact_link_priority_form_and_limited_requests(self):
        self.net[HOME] = (200,'''<a href="/contact">Contact us</a><a href="/careers">Sales positions</a>
          <a href="https://elsewhere.example.org/trade">Contact us</a><a href="http://www.example.org/trade">Wholesale</a>
          <a href="/b2b?token=fake">B2B</a><a href="/wholesale#business">Wholesale</a>
          <a href="/partners">Partners</a><a href="/login">Contact us</a>''')
        self.net[HOME+'wholesale'] = (200,FORM+'<a href="/">Contact</a>')
        self.net[HOME+'partners'] = (200,'partners@example.org')
        row = self.collect()['companies'][0]
        self.assertEqual(self.calls,[ROBOTS,HOME,HOME+'wholesale',HOME+'partners'])
        self.assertEqual(row['forms'],[HOME+'wholesale'])
        self.assertEqual(row['emails'][0]['source'],HOME+'partners')

    def test_application_evidence_preserves_origin_and_never_adds_requests(self):
        self.net[HOME]=(200,'''<a href="/dealer">Become a dealer</a>
          <a href="/contact">Contact us</a><p>sales@example.org</p>''')
        self.net[HOME+'contact']=(200,'''<a href="/new">Become a <strong>Supplier</strong></a>
          <a href="/other">Vendor application</a>''')
        report=self.collect()
        row=report['companies'][0]
        self.assertEqual(self.calls,[ROBOTS,HOME,HOME+'contact'])
        self.assertEqual(row['application'],dict(kind='supplier',source=HOME+'contact',url=HOME+'new',
                                                label='Become a Supplier'))
        self.assertIn('优先核对',row['nextStep'])
        self.assertIn('Before I apply',row['body'])
        self.assertNotIn('point me to the team',row['body'])
        self.assertEqual(row['nextStepSource'],HOME+'contact')
        with (self.dest/'客户清单.csv').open(encoding='utf-8-sig',newline='') as f:
            data=next(csv.DictReader(f))
        self.assertEqual(data['建议下一步'],row['nextStep'])
        self.assertEqual(data['建议来源页'],HOME+'contact')
        self.assertEqual(data['官网入口链接'],HOME+'new')
        for file in ('打开客户.html','开发信.md'):
            text=(self.dest/file).read_text()
            self.assertIn('建议下一步',text)
            self.assertIn(HOME+'new',text)
            self.assertNotIn(HOME+'dealer',text)

    def test_current_page_title_can_identify_supplier_application(self):
        title='Vendor Application - Sell Equipment With Commercial Cleaning Depot'
        target=HOME+'pages/vendor-application'
        self.net[HOME]=(200,'sales@example.org <a href="/pages/vendor-application">Sell with us</a>')
        self.net[target]=(200,'<html><head><title>'+title+'</title></head><body><h1>Sell with us</h1>'
                          +FORM+'</body></html>')
        row=self.collect()['companies'][0]
        self.assertEqual(self.calls,[ROBOTS,HOME,target])
        self.assertEqual(row['application'],dict(kind='supplier',source=target,url=target,label=title))
        self.assertIn('优先核对',row['nextStep'])
        self.assertEqual(row['nextStepSource'],target)
        self.assertEqual(row['email'],'sales@example.org')

    def test_visible_main_heading_and_conflicting_evidence(self):
        for html,kind in [
                ('<h1>Become a <b>Supplier</b></h1>','supplier'),
                ('<h1>Dealer application</h1>','dealer'),
                ('<title>Vendor application</title><h1>Applications closed</h1>',None),
                ('<title>Dealer application</title><h1>Vendor application</h1>',None),
                ('<svg><title>Vendor application</title></svg><h1 hidden>Become a supplier</h1>',None),
                ('<title>Contact</title><h1>Talk to us</h1><h2>Vendor Application</h2>',None)]:
            with self.subTest(html=html):
                parser=p.ContactPage()
                parser.feed(html)
                parser.close()
                parser.extract(HOME+('contact' if kind else 'vendor-application'),{'www.example.org'})
                self.assertEqual((parser.application or {}).get('kind'),kind)

    def test_explicit_supplier_links_do_not_create_a_mailbox_or_request(self):
        for path,label in [('CustomerService/ProspectiveSupplier','Prospective Suppliers'),
                           ('become_vendor','Become A Supplier'),
                           ('find/HelpCenter/becomeVendor.jsp','Become a B&H Vendor'),
                           ('new','New Vendor Form')]:
            with self.subTest(path=path),patch.object(p,'request',side_effect=self.respond):
                self.calls.clear()
                self.net[HOME]=(200,f'<a href="/{path}">{label}</a>')
                row=p.scan(COMPANY)
                self.assertEqual(self.calls,[ROBOTS,HOME])
                self.assertEqual(row['application'],dict(kind='supplier',source=HOME,url=HOME+path,label=label))
                self.assertEqual((row['status'],row['email'],row['forms']),('none','',[]))
                self.assertIn('不代表接受邮件',row['nextStep'])

    def test_public_supplier_headings_and_form_are_separate_evidence(self):
        for path,markup,label,email,has_form in [
                ('CustomerService/ProspectiveSupplier','<title>Prospective Supplier</title>',
                 'Prospective Supplier','',False),
                ('become_vendor','<h1>Become A Supplier</h1> suppliers@example.org',
                 'Become A Supplier','suppliers@example.org',False),
                ('new','<h3>New <b>Vendor</b> Form</h3><form><input type=email><textarea></textarea></form>',
                 'New Vendor Form','',True),
                ('new','<h3>New Vendor Form</h3>','', '',False),
                ('new','<h3 hidden>New Vendor Form</h3>'+FORM,'','',True),
                ('new','<h1>Dealer application</h1><h3>New Vendor Form</h3>'+FORM,'','',True),
                ('become_vendor','<h1>General inquiries</h1>','','',False),
                ('CustomerService/ProspectiveSupplier','<title>Contact us</title>','','',False)]:
            with self.subTest(path=path,markup=markup),patch.object(p,'request',side_effect=self.respond):
                url=HOME+path
                self.net[url]=(200,markup)
                row=p.scan(dict(COMPANY,url=url))
                if label:
                    self.assertEqual(row['application'],dict(kind='supplier',source=url,url=url,label=label))
                else:
                    self.assertNotEqual((row['application'] or {}).get('kind'),'supplier')
                self.assertEqual(row['email'],email)
                self.assertEqual(row['forms'],[url] if has_form else [])
        self.assertEqual(p.priority('/CustomerService/ProspectiveSupplier'),0)

    def test_supplier_entry_rejects_closed_existing_support_and_dealer_channels(self):
        for label,path in [('Prospective Suppliers – applications suspended','/new'),
                           ('New Vendor Form for existing vendors only','/new'),
                           ('Prospective Supplier','/CurrentVendorsOnly'),
                           ('New Vendor Form','/AfterSales'),
                           ('New Vendor Form','/warranty-claims'),
                           ('Vendor Application','/SupplierSupport'),
                           ('Prospective Supplier','/DealerApplication'),
                           ('Become a Distributor','/become_vendor'),
                           ('Become a vendor or reseller','/new'),
                           ('New Vendor Form','/new-vendor-login')]:
            with self.subTest(label=label,path=path):
                self.assertIsNone(p.application_kind(label,path))
        self.net[HOME]=(200,'<h1>Prospective Suppliers</h1><p>We are not currently accepting new vendors.</p>'
                            '<p>sales@example.org</p>'+FORM)
        report=self.collect()
        row=report['companies'][0]
        self.assertEqual((row['status'],row['application'],row['email'],row['forms'],row['subject']),
                         ('restricted',None,'',[],''))
        self.assertFalse(report['sent'])

    def test_supplier_heading_does_not_override_a_restricted_form_notice(self):
        for notice in ['This form is for existing vendors only.', 'For after-sales service only.',
                       'Applications are currently closed.', 'This form is for dealers only.']:
            with self.subTest(notice=notice),patch.object(p,'request',side_effect=self.respond):
                self.net[HOME]=(200,'<h1>New Vendor Form</h1><p>'+notice+'</p>'+FORM+'sales@example.org')
                row=p.scan(COMPANY)
                self.assertEqual((row['application'],row['email'],row['forms']),(None,'',[]))
                self.assertIn('先不联系',row['nextStep'])

    def test_dealer_applications_are_not_supplier_invitations(self):
        self.net[HOME]=(200,'''<p>sales@example.org</p><a href="/join">Dealer application</a>
          <a hidden href="/other">Supplier registration</a>
          <a href="https://elsewhere.example.org/new">Become a supplier</a>
          <a href="/signup">New vendor application</a>
          <a href="/new?key=private">New vendor application</a>''')
        row=self.collect(payload(companies=[dict(COMPANY,name='Ridge Team')]))['companies'][0]
        self.assertEqual(row['application']['kind'],'dealer')
        self.assertIn('不能作为采购依据',row['nextStep'])
        self.assertIn('销售邮箱',row['nextStep'])
        self.assertTrue(row['body'].startswith('Hello Ridge Team,'))
        self.assertEqual(self.calls,[ROBOTS,HOME])
        for label,path in [('Vendors','/vendor-application'),('Supplier registration closed','/new'),
                           ('Vendor application','/dealer-application'),('Supplier login','/supplier')]:
            self.assertIsNone(p.application_kind(label,path))

    def test_steps_cover_available_evidence_and_stop_on_refusal(self):
        self.net[HOME]=(200,'<a href="/new">Become a supplier</a><a href="/contact">Contact</a>')
        self.net[HOME+'contact']=(403,'')
        row=self.collect()['companies'][0]
        self.assertIsNone(row['application'])
        self.assertEqual(row['nextStepSource'],'')
        self.assertIn('暂停联系',row['nextStep'])
        for content,step in [(FORM,'表单'),('procurement@example.org','采购品类'),
                             ('sales@example.org','销售邮箱'),('No contact','先不联系')]:
            self.net[HOME]=(200,content)
            with patch.object(p,'request',side_effect=self.respond):
                row=p.scan(COMPANY)
            self.assertIn(step,row['nextStep'])
            self.assertEqual(row['nextStepSource'],HOME)

    def test_store_subdomain_accepts_printed_parent_role_but_never_navigates_to_parent(self):
        for host,parent in [('store.example.com','example.com'),('shop.camera.co.uk','camera.co.uk'),
                            ('www.store.camera.de','camera.de'),('b2b.camera.co.jp','camera.co.jp')]:
            with self.subTest(host=host),patch.object(p,'request',side_effect=self.respond):
                root='https://'+host+'/'
                self.net[root+'robots.txt']=(404,'')
                self.net[root]=(200,FORM+f'''<a href="mailto:sales@{parent}">Sales</a>
                    <a href="https://{parent}/contact">Contact us</a>
                    <p>casey@{parent} sales@other.{parent} sales@{parent}.elsewhere.org</p>''')
                self.calls.clear()
                row=p.scan(dict(COMPANY,url=root))
                self.assertEqual(row['status'],'email')
                self.assertEqual(row['emails'],[dict(email='sales@'+parent,role='销售',source=root)])
                self.assertEqual(row['forms'],[root])
                self.assertEqual(self.calls,[root+'robots.txt',root])

    def test_shared_hosts_public_suffixes_and_arbitrary_subdomains_cannot_claim_mailbox(self):
        for host in ('store.co.uk','store.co.jp','shop.myshopify.com','store.wordpress.com','shop.github.io',
                     'shop.tenant.myshopify.com','store.pages.dev','shop.uk.com','store.gmail.com',
                     'blog.example.com','customer.example.org','store.extra.example.com','store.netlify.app'):
            with self.subTest(host=host),patch.object(p,'request',side_effect=self.respond):
                root='https://'+host+'/'
                self.net[root+'robots.txt']=(404,'')
                self.net[root]=(200,'sales@'+host.split('.',1)[1])
                self.calls.clear()
                row=p.scan(dict(COMPANY,url=root))
                self.assertEqual(row['emails'],[])
                self.assertEqual(self.calls,[root+'robots.txt',root])

    def test_contact_pages_precede_generic_sales_and_exclude_policy_links(self):
        self.net[HOME]=(200,'''<a href="/pages/shipping-sales-tax">Shipping &amp; Sales Tax</a>
           <a href="/pages/authorized-dealer-warranty-information">Authorized Dealer Warranty</a>
           <a href="/pages/sales_policy">Sales Policy</a>
           <a href="/collections/contact-lenses">Contact lenses</a>
           <a href="/dealer-locator">Dealer locator</a>
           <a href="/sales">Sales</a>
           <a href="/pages/contact-us">Contact us</a>
           <a href="/inquiries">Get in touch</a>''')
        self.net[HOME+'pages/contact-us']=(200,FORM)
        self.net[HOME+'inquiries']=(200,'sales@example.org')
        row=self.collect()['companies'][0]
        self.assertEqual(self.calls,[ROBOTS,HOME,HOME+'pages/contact-us',HOME+'inquiries'])
        self.assertEqual(row['forms'],[HOME+'pages/contact-us'])
        self.assertEqual(row['email'],'sales@example.org')
        self.assertIsNone(p.priority('shipping-sales-tax'))
        self.assertIsNone(p.priority('authorized-dealer-warranty-information'))

    def test_no_inferred_address_form_or_script_request(self):
        self.net[HOME] = (200,'''<form name=newsletter><input type=email></form>
           <script>location.href="/contact"</script> sales [at] example.org
           <div>Our procurement director is Morgan N.</div><a href="/terms">Privacy</a>''')
        row = self.collect()['companies'][0]
        self.assertEqual(self.calls,[ROBOTS,HOME])
        self.assertEqual((row['status'],row['email'],row['forms']),('none','',[]))
        self.assertTrue(row['body'])

    def test_private_address_split_by_markup_and_hidden_links(self):
        self.net[HOME] = (200, '''<p>casey.<span>sales@example.org</span></p>
            <div class="visually-hidden"><a href="mailto:partners@example.org">Partners</a></div>
            <div class="d-none">wholesale@example.org</div><p>sales<span>@example.org</span></p>''')
        row = self.collect()['companies'][0]
        self.assertEqual(row['emails'],[dict(email='sales@example.org',role='销售',source=HOME)])
        self.assertIn('point me to the team',row['body'])
        self.assertNotIn('casey',str(row))

    def test_fifty_companies_maintain_order_and_separation(self):
        sites = [dict(COMPANY,name=f'Team {i}',url=f'https://team{i}.example.org/') for i in range(50)]
        for i,site in enumerate(sites):
            self.net[site['url']+'robots.txt'] = (200,'User-agent: *\nAllow: /')
            self.net[site['url']] = (200,f'<p>wholesale@team{i}.example.org</p>')
        result = self.collect(payload(companies=sites))
        self.assertEqual(len(self.calls),100)
        self.assertEqual(result['counts']['drafts'],50)
        for i,row in enumerate(result['companies']):
            self.assertEqual(row['email'],f'wholesale@team{i}.example.org')
            self.assertIn('wholesale team',row['body'])
            self.assertIn(f'Team {i}',row['subject'])

    def test_company_states_and_order(self):
        sites = [dict(COMPANY,name=f'Team {i}',url=f'https://shop{i}.example.org/') for i in range(5)]
        for company,result in zip(sites,[(200,FORM),(200,''),(403,''),TimeoutError(),(200,'sales@shop4.example.org')]):
            self.net[company['url']+'robots.txt'] = (200,'User-agent: *\nDisallow:')
            self.net[company['url']] = result
        result = self.collect(payload(companies=sites))
        self.assertEqual([row['status'] for row in result['companies']],['form','none','restricted','unavailable','email'])
        self.assertEqual(result['counts']['drafts'],4)
        self.assertEqual(len(set(r['subject'] for r in result['companies'])),5)
        self.assertEqual(result,json.loads((self.dest/'report.json').read_text()))

    def test_robots_denial_delay_wildcards_and_groups(self):
        for body in ('User-agent: *\nDisallow: /', 'User-agent: *\nAllow: /\nUser-agent: MerchantContacts\nDisallow: /$',
                     'User-agent: *\nDisallow: /*', '<html>Please sign in</html>', 'User-agent: *\nCrawl-delay: 40'):
            with self.subTest(body=body),patch.object(p,'request',side_effect=self.respond):
                self.net[ROBOTS]=(200,body)
                self.calls.clear()
                self.assertIn(p.scan(COMPANY)['status'],('restricted','unavailable'))
                self.assertEqual(self.calls,[ROBOTS])
        self.assertTrue(p.rule_matches('/business/sales','/business/*les$'))
        self.assertFalse(p.rule_matches('/business/sales/new','/business/*les$'))
        self.assertEqual(p.policy('User-agent: *\nRequest-rate: 1/12')[1],12)

    def test_robots_rechecked_after_redirect(self):
        self.net[ROBOTS] = (200,'User-agent: *\nDisallow: /private/\nAllow: /private/contact$')
        self.net[HOME] = (302,'https://example.org/contact')
        self.net['https://example.org/robots.txt'] = (200,'User-agent: *\nDisallow: /contact')
        result = self.collect()
        self.assertEqual(result['companies'][0]['status'],'restricted')
        self.assertEqual(self.calls,[ROBOTS,HOME,'https://example.org/robots.txt'])

    def test_no_redirect_to_other_domains_internal_addresses_or_authorized_pages(self):
        for destination in ('//bad.example.org/contact','http://www.example.org/contact',
                            'https://127.0.0.1/contact','/authorize?token=123','/login','/send','/register'):
            with self.subTest(destination=destination),patch.object(p,'request',side_effect=self.respond):
                self.net[HOME]=(302,destination)
                self.calls.clear()
                self.assertEqual(p.scan(COMPANY)['status'],'restricted')
                self.assertEqual(self.calls,[ROBOTS,HOME])

    def test_refusal_stops_requests_and_drafts(self):
        for response in [(200,'wholesale@example.org No solicitations.'),(200,'Please log in to continue'),
                         (200,'<input type=password>'),(200,'Keine Werbung'),(200,'営業目的のお問い合わせはお断りします。'),
                         (401,''),(403,''),(429,'')]:
            with self.subTest(response=response),patch.object(p,'request',side_effect=self.respond):
                self.net[HOME]=(200,'sales@example.org <a href="/contact">Contact</a><a href="/more">Contact</a>')
                self.net[HOME+'contact']=response
                self.calls.clear()
                row=p.scan(COMPANY)
                self.assertEqual(self.calls,[ROBOTS,HOME,HOME+'contact'])
                self.assertEqual((row['status'],row['email'],p.draft(payload(),row)['body']),('restricted','',''))

    def test_public_reader_only_requests_uncredentialed_html_and_text(self):
        with patch.object(p.catalog,'PublicConnection') as client:
            conn = client.return_value
            conn.getresponse.side_effect = [Response(b'User-agent: *\nDisallow:', 'text/plain'),
                                            Response(b'<p>business@example.org</p>')]
            row=p.scan(COMPANY)
            self.assertEqual(row['email'],'business@example.org')
            self.assertEqual([call.args for call in conn.request.call_args_list],[('GET','/robots.txt'),('GET','/')])
            for call in conn.request.call_args_list:
                self.assertFalse({'Authorization','Referer','Cookie'} & set(call.kwargs['headers']))
                self.assertFalse('body' in call.kwargs)
        for mime in ['application/json','text/html','image/png']:
            with self.subTest(mime=mime),patch.object(p.catalog,'PublicConnection') as client:
                client.return_value.getresponse.return_value=Response(b'fake',mime)
                self.assertEqual(p.scan(COMPANY)['status'],'restricted')
                self.assertEqual(client.call_count,1)

    def test_localized_drafts(self):
        row = dict(COMPANY,status='email',opening='')
        for market,phrase,pitch in [('US','assortment','The legs fold.'),('GB','range','The legs fold.'),
                                    ('DE','Antwort','Die Beine sind klappbar.'),('JP','返信','脚を折り畳めます。')]:
            spec=payload(market=market,pitch=pitch)
            draft=p.draft(spec,row)
            for term in [phrase,row['name'],spec['brand'],spec['product'],pitch,spec['url']]:
                self.assertIn(term,draft['body'])
        original=p.draft(payload(),dict(COMPANY,status='none'))
        self.assertIn(COMPANY['opening'],original['body'])
        self.assertNotIn(COMPANY['reason'],original['body'])
        self.assertNotIn('https',p.draft(payload(url=''),row)['body'])

    def test_english_subjects_preserve_complete_names_and_do_not_repeat_for(self):
        name='Car Supplies Warehouse'
        product='Handheld Turbo Jet Air Duster Concept for keyboard, electronics and car-vent cleaning'
        for market in ('US','GB'):
            for entry in (None,{'kind':'supplier'}):
                with self.subTest(market=market,entry=entry):
                    row=dict(COMPANY,status='none',name=name,application=entry)
                    draft=p.draft(payload(product=product,brand='',market=market),row)
                    self.assertEqual(draft['subject'],'Handheld Turbo Jet Air Duster Concept for '+name)
                    self.assertIn(product,draft['body'])
                    self.assertNotRegex(draft['subject'],r'(?i)\b(?:sample|order|free|guaranteed)\b')
        short=p.draft(payload(product='Duster for keyboards',brand=''),dict(COMPANY,status='form'))
        self.assertEqual(short['subject'],'North Ridge – Duster for keyboards')

    def test_long_indivisible_names_are_not_cut_mid_word(self):
        for name,product,expected in [('North Ridge','X'*160,'North Ridge'),
                                      ('Y'*150,'Micro Tripod','Micro Tripod'),
                                      ('Y'*150,'X'*160,'Product inquiry')]:
            with self.subTest(name=name,product=product):
                result=p.draft(payload(product=product,brand='Z'*100),dict(COMPANY,status='none',name=name))
                self.assertLessEqual(len(result['subject']),64)
                self.assertIn(expected,result['subject'])
                self.assertNotRegex(result['subject'],r'X|Y|Z|\.\.\.|…')
                self.assertIn(name,result['body'])
                self.assertIn(product,result['body'])

    def test_output_escaping_and_no_send_actions(self):
        x='</textarea><script>doBad()</script>'
        result=self.collect(payload(companies=[dict(COMPANY,name='=FORMULA()',opening=x,reason=x)]))
        page=(self.dest/'打开客户.html').read_text()
        self.assertNotIn(x,page)
        self.assertIn('&lt;/textarea&gt;',page)
        self.assertIn('form-action',page)
        self.assertIn('复制开发信',page)
        self.assertNotIn('mailto:',page)
        self.assertNotIn('fetch(',page)
        self.assertNotIn('<script>',(self.dest/'开发信.md').read_text())
        with (self.dest/'客户清单.csv').open(encoding='utf-8-sig',newline='') as fp:
            table=list(csv.DictReader(fp))
        self.assertEqual(table[0]['公司'],"'=FORMULA()")
        self.assertEqual(table[0]['开发信正文'],result['companies'][0]['body'])

    def follow_page(self):
        self.net[HOME]=(200,'<p>sales@example.org</p>')
        self.net['https://blocked.example.org/robots.txt']=(404,'')
        self.net['https://blocked.example.org/']=(403,'')
        report=self.collect(payload(companies=[dict(COMPANY,name='=FORMULA()',reason='x & "y"'),
                          dict(COMPANY,name='Blocked',url='https://blocked.example.org/')]))
        return report,(self.dest/'打开客户.html').read_text()

    def test_follow_up_controls_do_not_enable_outreach_or_storage(self):
        report,page=self.follow_page()
        self.assertIn('导出全部客户 CSV',page)
        self.assertEqual(page.count('<details><summary>跟进记录'),2)
        self.assertIn('<select class="stage" disabled><option>暂停联系</option></select>',page)
        self.assertEqual(page.count('class="draft"'),1)
        self.assertEqual(page.count('class="notes"'),2)
        self.assertFalse(report['sent'])
        for token in ('fetch(', 'localStorage', 'sessionStorage', 'indexedDB', 'mailto:', 'XMLHttpRequest'):
            self.assertNotIn(token,page)

    @unittest.skipUnless(shutil.which('node'),'Node is optional for testing the embedded CSV exporter')
    def test_export_edited_drafts_hidden_rows_and_formula_guard(self):
        report,page=self.follow_page()
        records=[html.unescape(raw) for raw in re.findall('data-record="([^"]+)"',page)]
        self.assertEqual(len(records),2)
        self.assertEqual(json.loads(records[0])['匹配理由'],'x & "y"')
        # Exercise the actual offline script without opening a browser or writing a download.
        harness=r"""
const source=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const ui={'#query':{value:'hidden'},'select':{value:''},'#total':{},'#download':{},'#exportNote':{}};
const records=source.map((record,i)=>{
 const fields={'aside':{textContent:'Company'},'.notes':{value:'\u200B＋1'},'.stage':{value:'已回复'},
  '.subject':{value:'\t=1+1'},'.draft':{value:'Line one, "two"\n=not a new cell'},'.copy':{},'output':{}};
 return {dataset:{record,status:i?'restricted':'email'},querySelector:key=>fields[key]};
});
const document={querySelectorAll:()=>records,querySelector:key=>ui[key]};
"""
        exercise=r"""
if(cards.some(c=>!c.hidden))throw Error('filter failed');
for(const v of [' =1','+1','-1','@test','\t＝2','\u200b－3','\n＠a']){
 if(csvCell(v)[1]!=="'") throw Error('unguarded formula prefix');
}
process.stdout.write(followCsv(cards));
"""
        source=harness+page.split('<script>')[1].split('</script>')[0]+exercise
        result=subprocess.run(['node','-e',source],input=json.dumps(records).encode(),
                              capture_output=True,timeout=10,check=True)
        self.assertTrue(result.stdout.startswith(b'\xef\xbb\xbf'))
        reader=csv.DictReader(io.StringIO(result.stdout.decode('utf-8-sig'),newline=''))
        first,locked=list(reader)
        self.assertEqual(reader.fieldnames,[*p.CSV_FIELDS,'跟进状态','下一步备注'])
        self.assertEqual(first['公司'],"'=FORMULA()")
        self.assertEqual(first['开发信主题'],"'\t=1+1")
        self.assertEqual(first['开发信正文'],'Line one, "two"\n=not a new cell')
        self.assertEqual(first['跟进状态'],'已回复')
        self.assertEqual(first['下一步备注'],"'\u200B＋1")
        self.assertEqual(locked['跟进状态'],'暂停联系')
        self.assertEqual(locked['核对状态'],report['companies'][1]['label'])
        for key in ('开发信正文','开发信主题','优先邮箱'):
            self.assertFalse(locked[key])

    def test_input_limits_and_existing_output(self):
        for bad in [payload(market='CA'),payload(pitch=''),payload(companies=[]),payload(companies=[COMPANY]*51),
                    payload(url='javascript:alert(1)'),payload(companies=[dict(COMPANY,url='https://www.example.org/#sales')]),
                    payload(companies=[dict(COMPANY,url='http://www.example.org/')])]:
            with self.subTest(keys=list(bad.keys())),self.assertRaises(ValueError):
                self.collect(bad)
        self.assertFalse(self.dest.exists())
        self.dest.mkdir()
        with self.assertRaises(ValueError):
            self.collect()
        self.assertFalse(self.calls)

    def test_cli_file_and_standard_input(self):
        spec=json.dumps(payload(),ensure_ascii=False).encode('utf-8')
        path=Path(self.temp.name)/'input.json'
        path.write_bytes(spec)
        for src,dest in [(str(path),self.dest),('-',self.dest.with_name('next'))]:
            with patch.object(p,'request',side_effect=self.respond),contextlib.redirect_stdout(io.StringIO()), \
                    patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(spec),encoding='utf-8')):
                self.assertEqual(p.main(['--input',src,'--out',str(dest)]),0)
                self.assertTrue((dest/'report.json').exists())


if __name__ == '__main__':
    unittest.main()
