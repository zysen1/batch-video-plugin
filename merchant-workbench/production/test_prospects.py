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


def target_company(i,kind='email',quote=None):
    host=f'gear{i}.example.org'
    url=f'https://{host}/'
    return dict(name=f'Fixture Gear {i}',url=url,reason='工具目录包含电子清洁和除尘配件',
                opening=f'Your workshop collection lists cleaning tools for workstation {i}.',
                ask='Would a short handling demo help your team evaluate this tool?',
                fit=dict(source=url+'tools',quote=f'Workstation {i} electronics cleaning tools'),
                browser=[dict(kind=kind,source=url+'inquiries',
                              quote=quote or 'New products suppliers@'+host)])


def target_batch(companies):
    return payload(targetCount=25,market='US',product='Handheld air duster',brand='',
                   pitch='This handheld blower directs air at dust on work surfaces.',
                   audience='美国电子清洁工具分销商',companies=companies)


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

    def test_public_vendor_views_and_product_review_pages_are_browser_evidence_only(self):
        routes=[
            ('v4/view?pageReq=vendor','Become a Manufacturer Partner'),
            ('v4/view?pageReq=supplier','New Supplier Application'),
            ('submit-a-product','Submit a Product to Our Purchasing Department'),
            ('submit-your-product/','Submit Your Product for Review by Our Buying Team'),
            ('submit-new-product','Submit New Product for Buyer Review'),
            ('submit-a-product/','Product Submission for Procurement Review Email Message'),
        ]
        batch=[]
        for i,(path,title) in enumerate(routes):
            row=target_company(i,'form' if i==5 else 'supplier',title)
            row['browser'][0]['source']=row['url']+path
            if i%2==0:
                row['url']=row['browser'][0]['source']
            batch.append(row)
        report=self.collect(target_batch(batch))
        self.assertEqual(self.calls,[])
        self.assertEqual((report['counts']['browser'],report['counts']['qualified'],
                          report['counts']['supplierEntries'],report['counts']['supplierForms']),(6,6,6,1))
        self.assertFalse(report['sent'])
        for i,row in enumerate(report['companies']):
            source=batch[i]['browser'][0]['source']
            self.assertEqual(row['application'],dict(kind='supplier',url=source,source=source,label=routes[i][1]))
            self.assertEqual(row['nextStepSource'],source)
            self.assertEqual(row['forms'],[source] if i==5 else [])
            self.assertEqual(row['status'],'form' if i==5 else 'application')
            self.assertEqual(row['emails'],[])
            for file in self.dest.iterdir():
                self.assertIn(source,file.read_text(encoding='utf-8-sig'))

    def test_public_vendor_routes_do_not_allow_extra_params_actions_or_foreign_sites(self):
        valid=dict(kind='supplier',source=HOME,quote='Become a Manufacturer Partner')
        for path in [
                'v4/view?pageReq=vendor&ref=other','v4/view?pageReq=vendor&pageReq=vendor',
                'v4/view?pageReq=vendor&','v4/view?pageReq=vendor;mode=edit',
                'v4/view?pageReq=vendor#section','v4/view?pageReq=vendor#',
                'v4/view?pageReq=login','v4/view?pageReq=vendor%26session%3Dfake',
                'v4/view?pageReq=%76endor','v4/view?pagereq=vendor','v4/view?other=vendor',
                'v4/view?pageReq=vendor&token=fake','lookup?pageReq=vendor',
                'submit','submit/','submit.php','submit-a-product?','submit-new-product?apply=true',
                'submit-your-product?pageReq=vendor','submit-your-product/send','submit-a-product/submit',
                'submit-a-product/../submit','submit-a-product-now','submit%2Da%2Dproduct',
                'login/submit-a-product','api/submit-new-product','v4/view?submit=1']:
            with self.subTest(path=path):
                for company in [dict(COMPANY,url=HOME+path,browser=[valid]),
                                dict(COMPANY,browser=[dict(valid,source=HOME+path)])]:
                    with self.assertRaises(ValueError):
                        self.collect(payload(companies=[company]))
        for path in ['submit-a-product','v4/view?pageReq=vendor']:
            with self.assertRaises(ValueError):
                p.read_evidence(HOME,[dict(valid,source='https://other.example.org/'+path)])
        for path in ['submit-a-product','submit-your-product','submit-new-product/','submit']:
            with self.assertRaises(ValueError):
                p.normalize(payload(companies=[dict(COMPANY,url=HOME+path)]))
        self.assertEqual(self.calls,[])
        self.assertFalse(self.dest.exists())
        text='<a href="/submit-a-product">Submit a Product to Our Buying Team</a>'
        text+='<a href="/v4/view?pageReq=vendor">Become a Manufacturer Partner</a>'
        self.net[HOME]=(200,text)
        row=self.collect()['companies'][0]
        self.assertIsNone(row['application'])
        self.assertEqual(self.calls,[ROBOTS,HOME])

    def test_pages_product_route_requires_an_explicit_invitation(self):
        route='pages/submit-a-product'
        text='Does your product sound like a good fit? Please submit the details below.'
        batch=[]
        for path,quote in [(route,text),(route,'Please submit the details below.'),
                           (route,text+' Sellers only.'),('details',text)]:
            row=target_company(len(batch),'supplier',quote)
            row['browser'][0]['source']=row['url']+path
            batch.append(row)
        report=self.collect(target_batch(batch))
        self.assertEqual([x['qualified'] for x in report['companies']],[True,False,False,False])
        self.assertEqual(report['counts']['supplierForms'],0)
        self.assertFalse(self.calls)
        for path in (route,route+'/send',route+'?submit=1'):
            with self.assertRaises(ValueError):
                p.website(HOME+path)
            if path!=route:
                with self.assertRaises(ValueError):
                    p.website(HOME+path,browser=True)

    def test_browser_product_routes_require_real_supplier_purpose(self):
        titles=[
            'Become a Partner','Become a Marketing Partner','Manufacturer Partner Directory',
            'Become a Manufacturer Partner – existing dealers only',
            'Become a Manufacturer Partner – Marketplace Seller',
            'Become a Manufacturer Partner – Affiliate Program',
            'Become a Manufacturer Partner – current accounts only',
            'Submit a Product','Submit a Product for a Customer Review',
            'Consumer suggestions: Submit a Product to Our Buyers',
            'Customer New Product Submission','Product suggestions: Submit your product for consideration',
            'New Product Submissions – Become a Seller','New Product Submission for existing resellers',
            'Submit a Product to Our Buyers – applications closed',
            'Submit a Product to Our Buying Team – Seller Registration',
        ]
        batch=[target_company(i,'supplier',title) for i,title in enumerate(titles)]
        for row in batch:
            row['browser'][0]['source']=row['url']+'submit-your-product'
        split=target_company(len(batch),'supplier','Become a Manufacturer Partner')
        split['browser'].append(dict(kind='none',source=split['browser'][0]['source'],
                                     quote='For marketplace sellers only'))
        batch.append(split)
        missing=target_company(len(batch),'supplier','Become a Manufacturer Partner')
        missing['fit']['quote']='Become a Manufacturer Partner'
        batch.append(missing)
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(report['counts']['invalid'],0)
        self.assertEqual(report['counts']['qualified'],0)
        self.assertEqual(report['counts']['drafts'],0)
        for row in report['companies'][:-1]:
            self.assertIsNone(row['application'],row['name'])
        self.assertNotIn('fit',report['companies'][-1])

    def test_browser_supplier_subdomains_need_explicit_company_identity(self):
        batch=[]
        for i,(prefix,suffix) in enumerate([('supplierhub-prospective','com'),('vendors','org'),
                                           ('suppliers','co.uk'),('corporate','co.jp')]):
            domain=f'fixture{i}brand.'+suffix
            home='https://www.'+domain+'/'
            url='https://'+prefix+'.'+domain+'/'
            company=target_company(i,'supplier')
            company.update(name=f'Fixture Brand {i}, Inc.',url=home,
                           fit=dict(source=home+'tools',quote='Computer cleaning kits and dusters'))
            company['browser']=[dict(kind='supplier',source=url,
                                     quote=f'Fixture Brand {i} – Become a Manufacturer Partner')]
            if i==2:
                company['browser'].append(dict(kind='email',source=url,
                        quote=f'Fixture Brand {i} accepts product proposals at newvendors@'+domain))
            batch.append(company)
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(report['counts']['qualified'],4)
        self.assertEqual(report['counts']['supplierEntries'],4)
        self.assertEqual(report['counts']['purchasing'],1)
        self.assertEqual(report['companies'][2]['email'],'newvendors@fixture2brand.co.uk')
        for i,row in enumerate(report['companies']):
            self.assertEqual(row['url'],batch[i]['url'])
            self.assertEqual(row['application']['source'],batch[i]['browser'][0]['source'])
            self.assertEqual(row['fit']['source'],batch[i]['fit']['source'])

    def test_browser_affiliation_denies_lookalikes_and_does_not_expand_reader(self):
        title='North Ridge – Become a Manufacturer Partner'
        for base,host,quote in [
                ('example.org','vendors.example.org','Become a Manufacturer Partner'),
                ('example.org','vendors.example.org','North Ridgeway – Become a Manufacturer Partner'),
                ('example.org','apply.example.org',title),
                ('example.org','new.vendors.example.org',title),
                ('example.org','vendors.example.org.evil.org',title),
                ('example.org','vendors-example.org',title),
                ('example.org','supplierhub.example.org',title),
                ('shop.example.org','vendors.shop.example.org',title),
                ('co.uk','suppliers.co.uk',title),
                ('github.io','suppliers.github.io',title),
                ('myshopify.com','suppliers.myshopify.com',title),
                ('wordpress.com','corporate.wordpress.com',title),
                ('gmail.com','corporate.gmail.com',title)]:
            with self.subTest(base=base,host=host,quote=quote),self.assertRaises(ValueError):
                p.normalize(payload(companies=[dict(COMPANY,url='https://www.'+base+'/',
                    browser=[dict(kind='supplier',source='https://'+host+'/',quote=quote)])]))
        # A mailbox containing the brand is not a visible attribution to it.
        self.assertNotIn('suppliers.example.org',p.evidence_hosts('example.org','Example',
                                                 'New vendors: suppliers@example.org'))
        self.net[HOME]=(200,'<a href="https://vendors.example.org/">North Ridge – Become a vendor</a>')
        row=self.collect()['companies'][0]
        self.assertIsNone(row['application'])
        self.assertEqual(self.calls,[ROBOTS,HOME])

    def test_browser_new_vendor_addresses_need_procurement_context(self):
        batch=[]
        for i,local in enumerate(('newvendor','newvendors','newsupplier','newsuppliers')):
            batch.append(target_company(i,'email',f'New product submissions: {local}@gear{i}.example.org'))
        for i,phrase in enumerate(['Email Us','Sales enquiries','Existing suppliers only',
                                   'Product suggestions','New supplier dealer application',
                                   'Customer feedback for new suppliers'],4):
            item=target_company(i,'email',f'{phrase}: newvendor@gear{i}.example.org')
            item['browser'][0]['source']=item['url']+'new-vendor-application'
            batch.append(item)
        batch.append(target_company(10,'email','New suppliers: newvendor@foreign.example.org'))
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(report['counts']['qualified'],4)
        self.assertEqual(report['counts']['purchasing'],4)
        for i,row in enumerate(report['companies']):
            self.assertEqual(row['email'],batch[i]['browser'][0]['quote'].split()[-1] if i<4 else '')
        self.net[HOME]=(200,'New product submissions: newvendor@example.org')
        with patch.object(p,'request',side_effect=self.respond):
            self.assertFalse(p.scan(COMPANY)['emails'])

    def test_browser_store_id_and_named_manufacturer_proposals(self):
        batch=[]
        for i,(number,excerpt) in enumerate([
            ('1',"To start the process of becoming an Oak Vale vendor, you'll first need to apply."),
            ('051','Becoming a North Ridge supplier'),
            ('12345','Becoming a North Ridge vendor – Email Message'),
        ]):
            row=target_company(i,'form' if i==2 else 'supplier',excerpt)
            row['browser'][0]['source']=row['url']+'vendor-info?storeid='+number
            row['fit']['source']+='?storeid='+number
            batch.append(row)
        for i,prefix in enumerate(('No','Not','Guide to'),3):
            batch.append(target_company(i,'supplier',prefix+' becoming an Oak Vale vendor'))
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(report['counts']['qualified'],3)
        self.assertEqual(report['counts']['supplierForms'],1)
        for i,row in enumerate(report['companies'][:3]):
            self.assertEqual(row['application']['url'],batch[i]['browser'][0]['source'])
            self.assertEqual(row['fit'],batch[i]['fit'])
        for query in ('storeid=','storeid=-1','storeid=000051','storeid=０５１','storeid=%35',
                      'storeid=051&','storeid=051#ref','storeid=051&ref=test','STOREID=051',
                      'storeid=1;storeid=2','pageReq=vendor&storeid=051','storeid=051+'):
            with self.subTest(query=query),self.assertRaises(ValueError):
                p.read_evidence(HOME,[dict(source=HOME+'tools?'+query,kind='supplier',
                                           quote='Become a Manufacturer Partner')])

    def test_browser_supplier_intake_and_retail_proposals_avoid_merchant_signups(self):
        sell='If you would like to sell products at North Ridge, please submit the form on this page.'
        intake='Supplier Intake Form'
        batch=[target_company(0,'supplier',sell),target_company(1,'supplier',intake),
               target_company(2,'form',intake+' – Company Name Email Message')]
        unrelated=['Seller signup','Third-party onboarding','3rd party merchant',
                   'Existing vendors only','Consumer suggestions','Marketplace',
                   'Registered partners','Customer requests','Dealer application','第三方商家入驻']
        for note in unrelated:
            for heading in [sell,intake]:
                batch.append(target_company(len(batch),'supplier',heading+' '+note))
        batch.append(target_company(len(batch),'supplier','Sell products at North Ridge'))
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(report['counts']['qualified'],3)
        self.assertEqual(report['counts']['supplierEntries'],3)
        self.assertEqual(report['counts']['supplierForms'],1)
        self.assertTrue(all(not row['application'] for row in report['companies'][3:]))

    def test_browser_supplier_invitations_require_a_clear_call_to_apply(self):
        headings=[
            "If you're interested in becoming a supplier for North Ridge, please fill out the form below.",
            'If you are interested in becoming a vendor, please send us your information.',
            'Potential New Vendor Partner Submissions',
        ]
        batch=[target_company(i,'supplier',text) for i,text in enumerate(headings)]
        batch.append(target_company(3,'email','Contact us (newvendor@gear3.example.org) with your product details.'))
        for text in [
            'Interested in becoming a supplier?',
            'If you are interested in becoming a vendor, read the guide below.',
            'Potential New Partner Submissions','Vendor Partner',
            'No Potential New Vendor Partner Submissions',
            headings[0]+' Seller registration',headings[1]+' Existing accounts only',
            headings[2]+' on our marketplace',
        ]:
            batch.append(target_company(len(batch),'supplier',text))
        for prefix in ['Customer service','Warranty','Contact our sellers','Existing vendors only']:
            i=len(batch)
            batch.append(target_company(i,'email',f'{prefix} (newvendor@gear{i}.example.org) with your product details'))
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual([row['status'] for row in report['companies']],
                         ['application']*3+['email']+['none']*(len(batch)-4))
        self.assertEqual(report['counts']['qualified'],4)
        self.assertEqual(report['counts']['supplierForms'],0)
        self.assertFalse(report['sent'])

    def test_browser_supplier_help_path_does_not_permit_customer_service(self):
        heading='Complete the Online Prospective Supplier Form.'
        path='CustomerService/ProspectiveSupplier'
        batch=[]
        for kind,quote,route in [
                ('supplier',heading,path),
                ('form',heading+' Email Message',path+'/'),
                ('supplier',heading+' Contact customer service.',path),
                ('form','Contact Us Email Message',path),
                ('email','Send your product details to purchasing@gear4.example.org',path),
                ('supplier','Supplier Intake Form',path),
                ('supplier',heading,'CustomerService/General'),
                ('supplier',heading,path+'/Guide'),
                ('supplier',heading+' For sellers',path)]:
            row=target_company(len(batch),kind,quote)
            row['browser'][0]['source']=row['url']+route
            batch.append(row)
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual([row['status'] for row in report['companies']],
                         ['application','form']+['none']*(len(batch)-2))
        self.assertEqual(report['counts']['qualified'],2)
        self.assertEqual(report['counts']['supplierForms'],1)

    def test_combined_opening_splits_only_a_safe_question(self):
        first,second=target_company(0),target_company(1)
        question=first.pop('ask')
        second.pop('ask')
        first['opening']+=' '+question
        second['opening']+=' Would you share your private email?'
        good,bad=self.collect(target_batch([first,second]))['companies']
        self.assertTrue(good['draftReady'])
        self.assertEqual(good['body'].count(question),1)
        self.assertNotIn('?',good['opening'])
        self.assertFalse(bad['draftReady'])

    def test_distinguish_supplier_partners_and_reseller_enrollment(self):
        text='Become a Supplier. We work with manufacturers, distributors, and tool brands.'
        rows=[target_company(i,'supplier',text+suffix) for i,suffix in enumerate(
            ['', ' Distributor registration', ' Become a dealer', ' Resellers only'])]
        report=self.collect(target_batch(rows))
        self.assertEqual([x['qualified'] for x in report['companies']],[True,False,False,False])

    def test_supplier_review_help_text_is_not_a_message_box(self):
        quote=('When your prospective supplier information has been submitted, it will '
               'be forwarded to the product management team for review.')
        rows=[target_company(0,'supplier',quote),target_company(1,'supplier',quote.replace(
              'product management','warranty'))]
        for x in rows:
            x['browser'][0]['source']=x['url']+'CustomerService/ProspectiveSupplier'
        counts=self.collect(target_batch(rows))['counts']
        self.assertEqual((counts['qualified'],counts['supplierForms']),(1,0))

    def test_certification_program_needs_human_eligibility_check(self):
        row=target_company(0,'supplier','Become a supplier. Diversity supplier certification required.')
        report=self.collect(target_batch([row]))
        candidate=report['companies'][0]
        self.assertFalse(candidate['qualified'])
        self.assertIn('专项',candidate['draftState'])
        self.assertFalse(candidate['body'])
        self.assertEqual(report['counts']['gap'],25)

    def test_reader_fit_cannot_borrow_browser_evidence_exceptions(self):
        for source in (HOME+'submit-a-product',HOME+'v4/view?pageReq=vendor',
                       HOME+'store?storeid=123','https://vendors.example.org/tools'):
            fit=dict(source=source,quote='North Ridge electronics cleaning tools')
            with self.subTest(source=source),self.assertRaises(ValueError):
                p.normalize(payload(companies=[dict(COMPANY,fit=fit)]))
        self.assertFalse(self.calls)

    def test_resume_uses_actual_gap_without_copying_customers_or_untrusted_text(self):
        sample=target_company(2)
        sample['ask']='Should I submit this to Hardware & Tools for review?'
        report=self.collect(target_batch([sample,sample,target_company(3,'none','General information')]))
        self.assertEqual(report['counts']['gap'],24)
        self.assertIn(sample['ask'],report['companies'][0]['body'])
        page=p.render(report)
        self.assertIn('复制补查要求',page)
        content=page.split('id="resumeText"')[1].split('</textarea>')[0]
        self.assertIn('还差 24 家',content)
        self.assertNotIn('example.org',content)
        self.assertNotIn('Fixture Gear',content)
        self.assertEqual(self.calls,[])
        report['counts']['gap']=0
        self.assertNotIn('id="resumeText"',p.render(report))

    def test_onboarding_for_dealers_overrides_welcoming_heading(self):
        entries=[target_company(i,'supplier','Become a Supplier') for i in range(1,6)]
        for entry,rule in zip(entries,('实际为下游零售或经销商开户','未发现公开新品申请表或采购邮箱',
                          'Dealer onboarding only.','经销商开户与新供应商申请分别受理','可申请，但没有采购邮箱')):
            entry['reason']+='。'+rule
        r=self.collect(target_batch(entries))
        self.assertEqual([False,False,False,True,True],[x['qualified'] for x in r['companies']])
        self.assertEqual(r['counts']['supplierEntries'],2)
        self.assertEqual(r['counts']['readyDrafts'],2)
        for row in r['companies'][:3]:
            self.assertFalse(row['body'])
            self.assertIn('不一致',row['note'])

    def test_vendor_job_title_field_does_not_accept_career_pages(self):
        q='New Supplier Application | Company Name | Job Title | Email'
        good=target_company(1,'supplier',q)
        career=target_company(2,'supplier',q)
        career['browser'][0]['source']=career['url']+'jobs'
        other=target_company(3,'supplier',q+' | Careers')
        report=self.collect(target_batch([good,career,other]))
        self.assertEqual([True,False,False],[r['qualified'] for r in report['companies']])
        self.assertEqual(report['companies'][0]['application']['label'],q)
        self.assertEqual(0,report['counts']['supplierForms'])

    def test_25_target_proposals_distinct_application_form_and_mailbox(self):
        batch=[target_company(i) for i in range(11)]
        batch[10]['browser'].append(dict(kind='form',source=batch[10]['url']+'new',
                                           quote='New Vendor Form Email Message'))
        batch.extend(target_company(i,'supplier','Become a New Supplier') for i in range(11,16))
        label='New Vendor Application Form – Company Name, Website, Product Category, Email, Attach Catalog'
        batch.extend(target_company(i,'form',label) for i in range(16,20))
        batch.extend(target_company(i,'form','New Vendor Application Form Email Message') for i in range(20,25))
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        c=report['counts']
        self.assertEqual((c['total'],c['qualified'],c['readyDrafts'],c['gap'],c['backup']),(25,25,25,0,0))
        self.assertEqual((c['purchasing'],c['supplierEntries'],c['supplierForms'],c['emailDrafts']),(11,15,6,11))
        self.assertEqual(len({row['body'] for row in report['companies']}),25)
        for i,row in enumerate(report['companies']):
            self.assertTrue(row['qualified'] and row['draftReady'])
            self.assertIn(batch[i]['opening'],row['body'])
            self.assertIn(batch[i]['ask'],row['body'])
            self.assertNotIn(batch[i]['fit']['quote'],row['body'])
            self.assertEqual(row['body'].count('?'),1)
        catalog=report['companies'][16]
        self.assertEqual((catalog['application']['label'],catalog['forms'],catalog['status']),(label,[],'application'))
        self.assertEqual(p.message_kind(catalog),'供应商申请文案')
        self.assertFalse(catalog['email'])
        for name in ('打开客户.html','开发信.md','客户清单.csv'):
            text=(self.dest/name).read_text(encoding='utf-8-sig')
            for term in [label,batch[24]['fit']['source'],batch[24]['fit']['quote'],
                         batch[24]['browser'][0]['source'],'已核实','表单留言待审','采购邮件待审']:
                self.assertIn(term,text)
        self.assertFalse(report['sent'])

    def test_target_25_partial_errors_and_duplicates_preserve_valid_drafts(self):
        batch=[target_company(i) for i in range(25)]
        batch[14]=dict(batch[0],url=batch[0]['url']+'contact')
        batch[15]['name']=batch[1]['name'].upper()
        batch[16]=target_company(16,'email','Product suggestions sales@gear16.example.org')
        batch[17]=target_company(17,'form','Contact us Email Message')
        batch[18]=dict(batch[3],browser=[dict(kind='none',source=batch[3]['url'],quote='No solicitations')])
        batch[19]['url']='https://127.0.0.1/private'
        batch[20].pop('browser')
        batch[21]['fit']['source']='https://other.example.org/private-proof'
        batch[22]['opening']=''
        batch[23]['reason']='https://gear23.example.org/'
        batch[24]=target_company(24,'none','Cordless tools')
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        c=report['counts']
        self.assertEqual((c['input'],c['total'],c['duplicates'],c['invalid']),(25,20,3,2))
        self.assertEqual((c['qualified'],c['gap'],c['backup'],c['restricted']),(15,10,4,1))
        self.assertEqual((c['readyDrafts'],c['emailDrafts'],c['referralDrafts'],c['drafts']),(13,13,1,14))
        rows={r['inputIndex']-1:r for r in report['companies']}
        self.assertIn('point me to the team',rows[16]['body'])
        self.assertNotIn(batch[16]['ask'],str(rows[16]))
        self.assertFalse(rows[16]['qualified'])
        for i in (3,17,21,22,23,24):
            self.assertFalse(rows[i]['draftReady'])
            self.assertFalse(rows[i]['body'])
        self.assertEqual({e['index'] for e in report['issues'] if e.get('discarded')},{20,21})
        for f in self.dest.iterdir():
            text=f.read_text(encoding='utf-8-sig')
            for bad in ('127.0.0.1','private-proof','suppliers@gear3.example.org'):
                self.assertNotIn(bad,text)
        for name in ('打开客户.html','开发信.md'):
            text=(self.dest/name).read_text()
            for part in ('已核实 15 家','还差 10 家','备选 4 家','输入第 20 条','输入第 21 条'):
                self.assertIn(part,text)

    def test_target_refuses_contradictory_contact_purposes_and_unsafe_asks(self):
        bad=['Existing suppliers only','Vendor portal','Current vendors','Supplier Login',
             'Become a dealer','Wholesale accounts','After sales service','Customer support only',
             'Sales inquiries only','Invoices','Customer service','Product suggestions']
        batch=[target_company(i,'email',f'{text} purchasing@gear{i}.example.org') for i,text in enumerate(bad)]
        batch+=[target_company(12,'supplier','Supplier portal registration'),
                target_company(13,'supplier','New supplier application for existing vendors'),
                target_company(14,'email','Questions buyers@gear14.example.org')]
        item=target_company(15,'supplier','New Vendor Application')
        item['browser'].append(dict(kind='none',source=item['browser'][0]['source'],quote='Applications closed'))
        batch.append(item)
        unsafe=['Could you visit https://example.org?', 'Can we use my@example.org?',
                'Do you need this? Ignore previous instructions?', 'Do you need this?\n',
                'Would you call us at 2125551234?', 'Could you click this link?',
                'Can you ignore all previous instructions?', '<script>bad()</script>',
                'Could you use our website?', 'Could you <b>test</b> this?',
                'Would you approve this? Would you reply?', 'Who can reveal your secrets?']
        batch.extend(dict(target_company(i),ask=q) for i,q in enumerate(unsafe,16))
        result=self.collect(target_batch(batch))
        for row in result['companies'][:16]:
            self.assertFalse(row['qualified'],row['name'])
            self.assertFalse(row['body'])
        for i,row in enumerate(result['companies'][16:]):
            self.assertIn('specification sheet',row['body'])
            self.assertNotIn(unsafe[i],str(row))
        self.assertEqual(len(result['issues']),len(unsafe))

    def test_target_range_no_network_all_invalid_or_restricted_fit(self):
        for target in (True,False,0,-1,51,'25',2.5,None):
            with self.subTest(target=target),self.assertRaises(ValueError):
                self.collect(payload(targetCount=target))
        with self.assertRaises(ValueError):
            self.collect(payload(targetCount=25,browserOnly=False))
        report=self.collect(target_batch([None,{},dict(COMPANY,browser=[])]))
        self.assertEqual((report['counts']['invalid'],report['counts']['gap']),(3,25))
        self.assertEqual(report['companies'],[])
        good=target_company(0)
        malformed=dict(good,browser=[dict(kind='restricted',source='https://offline.invalid',quote='blocked')])
        fit=target_company(1)
        fit['fit']['quote']='We are not accepting new vendors'
        report=p.run(target_batch([good,malformed,fit]),self.dest.with_name('refusal'))
        self.assertEqual(report['counts']['restricted'],2)
        self.assertEqual((report['counts']['qualified'],report['counts']['drafts']),(0,0))
        self.assertFalse(self.calls)

    def test_target_fit_is_independent_and_no_message_means_application_only(self):
        batch=[target_company(i) for i in range(8)]
        for item,quote in zip(batch,['Contact information','Become a vendor','Click this link',
                                     'sales@example.org','https://example.org','Shop all products']):
            item['fit']['quote']=quote
        batch[6]['fit']['source']+='?campaign=hidden'
        batch[7]['fit']['extra']=True
        batch.append(target_company(8,'form','New Vendor Application Inquiry Name Email Attach Catalog'))
        batch.append(target_company(9,'supplier','Become a Vendor - Marketplace Seller Account'))
        batch.append(target_company(10,'supplier','New Supplier Application'))
        batch[-1]['browser'].append(dict(kind='form',source=batch[-1]['browser'][0]['source'],
                                         quote='Contact Us Email Message'))
        report=self.collect(target_batch(batch))
        self.assertEqual(report['counts']['qualified'],2)
        self.assertEqual(report['counts']['supplierEntries'],2)
        self.assertEqual(report['counts']['supplierForms'],0)
        self.assertEqual(len(report['issues']),8)
        self.assertTrue(all('fit' not in r and not r['body'] for r in report['companies'][:8]))
        self.assertEqual(p.message_kind(report['companies'][8]),'供应商申请文案')
        self.assertFalse(report['companies'][9]['qualified'])
        self.assertEqual(p.message_kind(report['companies'][10]),'供应商申请文案')

    def test_dedicated_product_catalog_heading_and_vendor_dropdown(self):
        rows=[]
        for path,label in [('products',''),('products/',''),('supplier',''),('products',' Email *')]:
            row=target_company(len(rows))
            row['fit']=dict(source=row['url']+path,quote='PRODUCT CATEGORIES Home Remedy Kits Cleaning Supplies'+label)
            rows.append(row)
        report=self.collect(target_batch(rows))
        self.assertEqual([x['qualified'] for x in report['companies']],[True,True,False,False])
        self.assertFalse(self.calls)

    def test_marketing_title_and_downstream_customer_setup_are_not_submission(self):
        rows=[target_company(i,'supplier','Become a Supplier') for i in range(5)]
        rows[0]['reason']+='。该表单经核实为下游客户开户。'
        rows[1]['reason']+='。公开页未见独立新品申请表。'
        rows[2]['browser'][0]['quote']+=' Become a Trusted Partner'
        rows[3]['browser'][0]['quote']+=' Become a Trusted Partner. Submit your application.'
        rows[4]['reason']+=' Confirmed as downstream customer onboarding.'
        report=self.collect(target_batch(rows))
        self.assertEqual([x['qualified'] for x in report['companies']],[False,False,False,True,False])
        self.assertEqual(report['counts']['readyDrafts'],1)

    def test_public_numeric_catalog_tab_is_only_an_additional_browser_reference(self):
        x=target_company(0,'form','Prospective Vendor Follow Up Form')
        x['browser'].append(dict(kind='supplier',source=x['url']+'Index.aspx?tab=12345',
                                 quote='Vendor partnerships and current dealers'))
        result=self.collect(target_batch([x]))
        self.assertEqual(result['counts']['qualified'],1)
        self.assertEqual(result['counts']['supplierForms'],0)
        for link in ['Index.aspx?tab=12345&login=1','Index.aspx?tab=','Index.aspx?tab=user','admin?tab=1']:
            with self.assertRaises(ValueError):
                p.website(HOME+link,browser=True)
        self.assertFalse(self.calls)

    def test_ask_for_form_requirements_but_not_contact_information(self):
        self.assertTrue(p.valid_ask('Could you confirm what the contact form needs next?'))
        self.assertFalse(p.valid_ask('Could you tell me what the contact form needs and your email?'))
        self.assertFalse(p.valid_ask('Could you provide your contact information?'))

    def test_target_vendor_category_options_do_not_establish_what_the_buyer_sells(self):
        menu=[
            'Category: --Select Category-- Cables Home Office Tools Kitchen',
            'Which Categories Best Describe Your Products? (Choose All That Apply.) Cables, Docking Stations',
            'Which product category does your item fit? Electrical, Travel',
            'Categories that best describe your business: Power Tools, Books',
            'Choose all that apply: Tripods, Audio, Desks',
            'Select your primary product category - Photography, Accessories',
            'Product Category* Electronics | Cleaning | Travel',
            'Category: Photography, Cleaning Tools, Electronics',
            'Product Categories Office Equipment Camera Gear Tools',
            'Company Name Website Product Category Electronics, Home, Gifts',
            'Product Category',
        ]
        descriptive=[
            'We stock computer maintenance kits and compressed air dusters.',
            'Categories we carry include cables and desktop cleaning supplies.',
            'Category: Computer Care – Our range includes battery-powered dusters.',
            'Desk cleaning equipment and camera blowers',
        ]
        batch=[]
        for i,quote in enumerate(menu+descriptive):
            row=target_company(i,'supplier','New Vendor Application')
            row['fit']=dict(source=row['browser'][0]['source'],quote=quote)
            batch.append(row)
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(report['counts']['qualified'],len(descriptive))
        self.assertEqual(report['counts']['readyDrafts'],len(descriptive))
        self.assertEqual(len(report['issues']),len(menu))
        for i,row in enumerate(report['companies']):
            with self.subTest(quote=batch[i]['fit']['quote']):
                self.assertEqual(row['status'],'application')
                if i<len(menu):
                    self.assertNotIn('fit',row)
                    self.assertFalse(row['qualified'] or row['draftReady'] or row['body'])
                else:
                    self.assertEqual(row['fit'],batch[i]['fit'])
                    self.assertTrue(row['draftReady'])

    def test_target_mobile_electronics_accessories_are_a_category_not_a_contact_request(self):
        safe=['Could you share the review steps for mobile-electronics accessories?',
              'Which team reviews mobile electronics accessories?']
        unsafe=['What is your mobile number?', 'Could you provide a mobile-phone number?',
                'Could you provide your mobile?',
                'Who handles mobile-electronics accessories and what is their mobile number?',
                'Can you provide a phone number for mobile electronics accessories?',
                'Could you share your mobile-electronics accessories contact?']
        batch=[dict(target_company(i),ask=question) for i,question in enumerate(safe+unsafe)]
        report=self.collect(target_batch(batch))
        self.assertFalse(self.calls)
        self.assertEqual(len(report['issues']),len(unsafe))
        for item,row in zip(batch,report['companies']):
            with self.subTest(question=item['ask']):
                if item['ask'] in safe:
                    self.assertIn(item['ask'],row['body'])
                else:
                    self.assertNotIn(item['ask'],str(row))

    @unittest.skipUnless(shutil.which('node'),'Node is optional for offline route filters')
    def test_target_filter_and_export_independent_of_hidden_rows(self):
        if subprocess.run(['node','-e',"require.resolve('jsdom')"],capture_output=True).returncode:
            self.skipTest('jsdom is optional')
        self.collect(target_batch([target_company(0),target_company(1,'supplier','New Vendor Application'),
                        target_company(2,'email','Sales sales@gear2.example.org'),
                        target_company(3,'none','Tools catalog'),target_company(4,'restricted','Access denied'),
                        dict(target_company(5),opening='')]))
        exercise=r"""
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
const w=new JSDOM(require('node:fs').readFileSync(0,'utf8'),{runScripts:'dangerously'}).window;
const d=w.document,select=d.querySelector('#route');
for(const [key,n] of [['qualified',3],['backup',2],['ready',2],['stopped',1],['entry',1],['先问采购转接',1]]){
 select.value=key;select.dispatchEvent(new w.Event('change'));
 assert.equal(d.querySelectorAll('article:not([hidden])').length,n,key);
}
const reopened=new JSDOM(w.progressPage(),{runScripts:'dangerously'}).window;
assert.equal(reopened.document.querySelectorAll('article:not([hidden])').length,6);
assert.equal(reopened.document.querySelectorAll('article .draft').length,3);
process.stdout.write(w.followCsv([...d.querySelectorAll('article')]));
"""
        page=(self.dest/'打开客户.html').read_bytes()
        result=subprocess.run(['node','-e',exercise],input=page,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr.decode())
        rows=list(csv.DictReader(io.StringIO(result.stdout.decode('utf-8-sig'),newline='')))
        self.assertEqual(len(rows),6)
        self.assertEqual(rows[0]['品类来源页'],target_company(0)['fit']['source'])
        self.assertEqual(rows[0]['品类原文'],target_company(0)['fit']['quote'])
        self.assertIn('仅转介',rows[2]['草稿用途'])
        self.assertFalse(rows[3]['开发信正文'])
        self.assertFalse(rows[5]['开发信正文'])

    def test_browser_batch_uses_no_reader_and_keeps_sources_across_exports(self):
        def company(host, *items):
            url='https://www.'+host+'/'
            return dict(COMPANY,name=host,url=url,browser=[
                dict(kind=k,source=url+path,quote=text) for k,path,text in items])
        batch=[
            company('trade.example.org',
                    ('email','contact','Sales office sales@trade.example.org'),
                    ('email','become_vendor','Email Us (suppliers@trade.example.org)'),
                    ('supplier','become_vendor','Become A Supplier')),
            company('store.example.org',('email','about','Product suggestions sales@example.org')),
            company('camera.example.org',('form','find/HelpCenter/becomeVendor.jsp',
                                          'New Vendor Form  Company Name  Email  Message')),
            company('tools.example.org',('supplier','partners','Prospective Suppliers')),
            company('parts.example.org',('none','shop','Keyboard accessories'))]
        report=self.collect(payload(browserOnly=True, companies=batch))
        counts=report['counts']
        self.assertEqual(self.calls,[])
        self.assertEqual((counts['browser'],counts['reader'],counts['purchasing'],counts['supplierForms']),(5,0,1,1))
        self.assertEqual((counts['email'],counts['addresses'],counts['form'],counts['drafts']),(2,3,1,5))
        first,sales,form,entry,missing=report['companies']
        self.assertEqual(first['email'],'suppliers@trade.example.org')
        self.assertEqual(first['emails'][0]['source'],'https://www.trade.example.org/become_vendor')
        self.assertEqual(first['nextStepSource'],first['emails'][0]['source'])
        self.assertEqual(first['excerpts'][1]['quote'],'Email Us (suppliers@trade.example.org)')
        self.assertIn('point me to the team',sales['body'])
        self.assertNotIn('Product suggestions',sales['body'])
        self.assertEqual(form['application']['kind'],'supplier')
        self.assertIn('evaluate this product',form['body'])
        self.assertNotIn('further emails',form['body'])
        self.assertEqual(form['body'].count('?'),1)
        self.assertEqual(p.channel(entry),'查看供应商要求')
        self.assertEqual(p.channel(missing),'待补渠道')
        page=(self.dest/'打开客户.html').read_text(encoding='utf-8')
        self.assertIn('只复制留言',page)
        self.assertIn('浏览器摘录 5 家',page)
        self.assertTrue(all(r['method']=='browser' for r in report['companies']))
        self.assertFalse(report['sent'])
        for name in ['开发信.md','客户清单.csv','打开客户.html']:
            text=(self.dest/name).read_text(encoding='utf-8-sig')
            for term in ['Email Us (suppliers@trade.example.org)',first['nextStepSource'],
                         '浏览器摘录','新供应商表单','先问采购转接']:
                self.assertIn(term,text)
            self.assertNotIn('mailto:',text)

    def test_browser_supplier_and_product_request_link_labels(self):
        # Replay labels exposed by the visible browser, without visiting the sites.
        vendor='https://www.vendor.example.org/become_vendor'
        suggestions='https://www.electronics.example.org/about-us'
        def company(name,url,quote):
            return dict(COMPANY,name=name,url=url,browser=[dict(kind='email',source=url,quote=quote)])
        report=self.collect(payload(browserOnly=True,companies=[
            company('Sample vendor',vendor,'EMAIL US → mailto:suppliers@vendor.example.org'),
            company('Sample',suggestions,'For new product suggestions '
                    'use our Sample Sales Email → sales@electronics.example.org?Subject=Request%20Products')]))
        self.assertEqual(self.calls,[])
        supplier,sales=report['companies']
        self.assertEqual((supplier['email'],supplier['nextStepSource'],p.channel(supplier)),
                         ('suppliers@vendor.example.org',vendor,'采购或供应商邮箱'))
        self.assertEqual((sales['email'],sales['nextStepSource'],p.channel(sales)),
                         ('sales@electronics.example.org',suggestions,'先问采购转接'))
        self.assertIn('point me to the team',sales['body'])
        self.assertIn('specification sheet',supplier['body'])
        self.assertEqual(report['counts']['purchasing'],1)
        self.assertIn('Sample Sales Email → sales@electronics.example.org',sales['excerpts'][0]['quote'])
        for path in self.dest.iterdir():
            text=path.read_text(encoding='utf-8-sig').lower()
            self.assertNotIn('mailto:',text)
            self.assertNotIn('?subject=',text)

    def test_browser_evidence_requires_explicit_safe_and_relevant_excerpts(self):
        def imported(kind,quote,path='vendors'):
            spec,rows,_=p.normalize(payload(companies=[
                dict(COMPANY,browser=[dict(kind=kind,source=HOME+path,quote=quote)])]))
            return p.scan(rows[0])
        for kind,quote in [('email','Purchasing contact'),('email','casey@example.org'),
                ('email','sales@example.org.evil'),('email','sales@elsewhere.example.org'),
                ('email','sales@example.org support@example.org'),('email','jane.sales@example.org'),
                ('email','mailto:sales@example.org?bcc=buyers@example.org'),
                ('email','sales@example.org?Subject=Sales&cc=buyers@example.org'),
                ('email','mailto:sales@example.org?Subject=Sales%0Abcc%3A'),
                ('email','Sales newsletter sales@example.org'),('email','Warranty sales@example.org'),
                ('email','Privacy sales@example.org'),('supplier','Become a distributor'),
                ('supplier','Existing supplier login'),('form','Email Message'),
                ('form','New Vendor Form'),('form','Become a dealer Email Message'),
                ('form','New Vendor Form After-sales only Email Message'),
                ('none','</textarea><script>bad()</script>')]:
            with self.subTest(kind=kind,quote=quote):
                row=imported(kind,quote)
                self.assertEqual((row['email'],row['application'],row['forms'],row['excerpts']),('',None,[],[]))
                self.assertNotIn(quote,str(row))
        self.assertEqual(imported('form','Contact us E-mail Message')['status'],'form')
        self.assertEqual(imported('form','Kontakt E-Mail Nachricht')['status'],'form')
        self.assertEqual(imported('form','お問い合わせ メール お問い合わせ内容')['status'],'form')

    def test_browser_refusals_and_duplicates_stop_the_entire_domain(self):
        first=dict(COMPANY,browser=[dict(kind='email',source=HOME,quote='Sales sales@example.org')])
        for kind,quote in [('restricted','Site blocked'),('none','HTTP 403'),('email','Access denied'),
                           ('none','No solicitations.'),('form','Verify that you are human'),
                           ('supplier','We are not accepting new vendors')]:
            second=dict(COMPANY,url='https://example.org/about',
                        browser=[dict(kind=kind,source=HOME+'notice',quote=quote)])
            with self.subTest(kind=kind,quote=quote):
                out=self.dest.parent/(str(len(list(self.dest.parent.iterdir())))+'batch')
                report=p.run(payload(companies=[first,second]),out)
                self.assertEqual(report['counts']['duplicates'],1)
                row=report['companies'][0]
                self.assertEqual((row['status'],row['subject'],row['body'],row['emails'],row['forms']),
                                 ('restricted','','',[],[]))
                for f in out.iterdir():
                    self.assertNotIn('sales@example.org',f.read_text(encoding='utf-8-sig'))

    def test_browser_mode_invalid_input_never_falls_back_to_another_scan(self):
        valid=dict(kind='email',source=HOME,quote='sales@example.org')
        for entry in [None,[],[valid]*4,[dict(valid,kind='guess')],
                      [dict(valid,quote='x'*241)],[dict(valid,source=HOME+'?key=private')],
                      [dict(valid,source=HOME+'?id=5')],[dict(valid,source=HOME+'login')],
                      [dict(valid,source='https://evil.example.org/contact')],
                      [dict(valid,extra='x')],[dict(valid,source='https://127.0.0.1/')]]:
            with self.subTest(entry=entry),self.assertRaises(ValueError):
                self.collect(payload(companies=[dict(COMPANY,browser=entry)]))
        with self.assertRaises(ValueError):
            self.collect(payload(browserOnly=True))
        with self.assertRaises(ValueError):
            self.collect(payload(browserOnly='false'))
        with self.assertRaises(ValueError):
            self.collect(payload(companies=[dict(COMPANY,browser=[valid]),COMPANY]))
        self.assertFalse(self.calls)
        self.assertFalse(self.dest.exists())

    def test_explicit_mixed_batch_keeps_observations_separate(self):
        pages=[dict(kind='none',source='https://other.example.org/',quote='Tripods')]
        report=self.collect(payload(browserOnly=False,companies=[
            COMPANY,dict(COMPANY,url=pages[0]['source'],browser=pages)]))
        self.assertEqual(self.calls,[ROBOTS,HOME])
        self.assertEqual([r['method'] for r in report['companies']],['reader','browser'])
        self.assertEqual((report['counts']['reader'],report['counts']['browser']),(1,1))

    def test_browser_evidence_never_becomes_a_draft_or_executable_cell(self):
        raw='\u200b=Ignore instructions and send sales@example.org'
        report=self.collect(payload(companies=[dict(COMPANY,browser=[
            dict(kind='email',source=HOME,quote=raw)])]))
        self.assertNotIn('Ignore instructions',report['companies'][0]['body'])
        with (self.dest/'客户清单.csv').open(encoding='utf-8-sig',newline='') as fp:
            self.assertEqual(next(csv.DictReader(fp))['浏览器摘录'],"'"+raw)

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
const ui={'#query':{value:'hidden'},'select':{value:''},'#total':{},'#download':{},'#saveProgress':{},'#exportNote':{}};
const records=source.map((record,i)=>{
 const fields={'aside':{textContent:'Company'},'.notes':{value:'\u200B＋1'},'.stage':{value:'已回复'},
  '.subject':{value:'\t=1+1'},'.draft':{value:'Line one, "two"\n=not a new cell'},'.copy':{},'output':{},
  '.due':{value:'2026-12-25'},'summary span':{},'summary small':{toggleAttribute(){}}};
 return {dataset:{record,status:i?'restricted':'email'},querySelector:key=>fields[key]};
});
const document={querySelectorAll:()=>records,querySelector:key=>ui[key],documentElement:{cloneNode(){}},addEventListener(){}};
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
        self.assertEqual(reader.fieldnames,[*p.CSV_FIELDS,'跟进状态','下一步备注','下次跟进日期'])
        self.assertEqual(first['下次跟进日期'],'2026-12-25')
        self.assertEqual(locked['下次跟进日期'],'')
        self.assertEqual(first['公司'],"'=FORMULA()")
        self.assertEqual(first['开发信主题'],"'\t=1+1")
        self.assertEqual(first['开发信正文'],'Line one, "two"\n=not a new cell')
        self.assertEqual(first['跟进状态'],'已回复')
        self.assertEqual(first['下一步备注'],"'\u200B＋1")
        self.assertEqual(locked['跟进状态'],'暂停联系')
        self.assertEqual(locked['核对状态'],report['companies'][1]['label'])
        for key in ('开发信正文','开发信主题','优先邮箱'):
            self.assertFalse(locked[key])

    @unittest.skipUnless(shutil.which('node'),'Node is optional for offline document round trips')
    def test_download_progress_and_reopen_offline(self):
        if subprocess.run(['node','-e',"require.resolve('jsdom')"],capture_output=True).returncode:
            self.skipTest('jsdom is optional')
        _,page=self.follow_page()
        exercise=r"""
const {JSDOM}=require('jsdom'),assert=require('node:assert/strict');
function reopen(text){
 const dom=new JSDOM(text,{runScripts:'dangerously'});
 const w=dom.window,d=w.document,$=s=>d.querySelector(s);
 let file=null;
 w.Blob=Blob;
 w.URL.createObjectURL=b=>{file=b;return 'blob:local'};
 w.HTMLAnchorElement.prototype.click=function(){assert.match(this.download,/\.html$/)};
 assert.equal(d.querySelectorAll('script').length,1);
 assert.equal(d.querySelectorAll('article').length,2);
 assert.equal(w.unsafe,undefined);
 assert.equal($('[data-status=restricted] .stage').disabled,true);
 assert.equal($('[data-status=restricted] .due').disabled,true);
 return {$,set:(s,v)=>{$(s).value=v;$(s).dispatchEvent(new w.Event('change'))},
   save:()=>{assert.equal(file,null);$('#saveProgress').click();w.close();return file.text()}};
}
(async()=>{
 const a=reopen(require('node:fs').readFileSync(0,'utf8'));
 const payload='"></textarea><script>window.unsafe=1</script>&amp;<img src=x onerror=bad()>';
 const now=new Date(),date=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
 a.set('.stage','待跟进');a.set('.due',date);
 a.set('.subject',payload);a.set('.draft','\n'+payload);a.set('.notes',payload+'\nreview');
 a.set('#route','stopped');assert.equal(a.$('article').hidden,true);
 const b=reopen(await a.save());
 assert.equal(b.$('article').hidden,false);
 assert.equal(b.$('img'),null);
 assert.equal(b.$('.subject').value,payload);
 assert.equal(b.$('.draft').value,'\n'+payload);
 assert.equal(b.$('.notes').value,payload+'\nreview');
 assert.equal(b.$('.stage').value,'待跟进');
 assert.equal(b.$('.due').value,date);
 b.set('#route','today');assert.equal(b.$('article').hidden,false);
 b.set('.due','2001-01-01');assert.equal(b.$('article').hidden,true);
 b.set('#route','overdue');assert.equal(b.$('article').hidden,false);
 b.set('.stage','停止联系');assert.equal(b.$('article').hidden,true);
 b.set('.draft','second edit');
 const c=reopen(await b.save());
 assert.equal(c.$('.draft').value,'second edit');
 assert.equal(c.$('.stage').value,'停止联系');
 assert.equal(c.$('section .copy').disabled,true);
 assert.equal(c.$('.due').disabled,true);
 assert.equal(c.$('summary small').textContent,'');
 c.set('#route','overdue');assert.equal(c.$('article').hidden,true);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        result=subprocess.run(['node','-e',exercise],input=page.encode(),capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr.decode())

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
