"""Offline checks for public gallery extraction. No live services or accounts."""
import io
import json
import socket
import struct
import tempfile
import time
import unittest
import zlib
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch

from production import catalog


BASE = 'https://www.example.org/products/test-product'
PAGE = BASE + '?color=selected'
HOSTS = catalog.brand_hosts('www.example.org')


def png(color=3, size=320):
    def chunk(tag, body):
        return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body))
    header = struct.pack('>2I5B', size, size, 8, 0, 0, 0, 0)
    pixels = (b'\x00' + bytes([color]) * size) * size
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


class Response(io.BytesIO):
    def __init__(self, body=b'', status=200, mime='text/html', **headers):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        self.headers['Content-Type'] = mime
        for k, v in headers.items():
            self.headers[k] = v

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


def parse(html):
    page = catalog.ProductPage()
    page.feed(html)
    page.close()
    return page


class CatalogTests(unittest.TestCase):
    def test_url_restrictions(self):
        for url in [
            'http://www.example.org/shop', 'file:///tmp/a', 'https://127.0.0.1/shop',
            'https://2130706433/shop', 'https://[::1]/', 'https://u:p@www.example.org/p',
            'https://www.example.org:8443/p', 'https://www.example.org/login',
            'https://www.example.org/%0d%0a', 'https://www.example.org/%5C',
            PAGE + '&access_token=priv', PAGE + '&x-amz-signature=fake', PAGE + '&api_key=key',
            PAGE + '&%74oken=hidden', PAGE + '#secret', 'https://www.example.org.evil.org/',
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                catalog.check_url(url, HOSTS)
        self.assertEqual(catalog.check_url(PAGE, HOSTS).hostname, 'www.example.org')
        catalog.check_url('https://images.example.org/shirt.jpg', HOSTS)

    def test_rejects_nonpublic_answers_including_mixed_dns(self):
        for ip in ['127.0.0.1', '0.0.0.0', '10.0.0.1', '172.17.0.1', '192.168.0.10',
                   '224.0.0.1', '169.254.169.254', '100.64.0.1', '::1', 'fc00::1', 'ff02::1',
                   '::ffff:127.0.0.1', '64:ff9b::a9fe:a9fe', '2002:7f00:1::']:
            self.assertFalse(catalog.public_ip(ip), ip)
        rows = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443))
                for ip in ['8.8.8.8', '10.1.1.1']]
        with patch('socket.getaddrinfo', return_value=rows), patch('socket.socket') as s:
            with self.assertRaises(ValueError):
                catalog.PublicConnection('www.example.org').connect()
            s.assert_not_called()

    def test_tls_connects_only_to_checked_address_but_verifies_hostname(self):
        row = (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('8.8.8.8', 443))
        connection = catalog.PublicConnection('www.example.org')
        connection._context = Mock()
        with patch('socket.getaddrinfo', return_value=[row]) as resolve, patch('socket.socket') as s:
            connection.connect()
            sock = s.return_value.__enter__.return_value
            sock.connect.assert_called_once_with(row[4])
            connection._context.wrap_socket.assert_called_once_with(sock, server_hostname='www.example.org')
            resolve.assert_called_once()

    def test_redirects_and_binary_types_are_revalidated(self):
        for url in ['http://www.example.org', 'https://localhost/', '//other.example.net/image.jpg',
                    '/account/login', '/logo.jpg', '/track.mp3', '/demo%2Emp4', '/a?token=value']:
            with self.subTest(url=url), patch.object(catalog, 'PublicConnection') as connect:
                connect.return_value.getresponse.return_value = Response(status=302, Location=url)
                with self.assertRaises(ValueError):
                    catalog.fetch(PAGE, HOSTS, image=True)
                self.assertEqual(connect.call_count, 1)
        with patch.object(catalog, 'PublicConnection') as connect:
            connect.return_value.getresponse.side_effect = [
                Response(status=301, Location='/public/jacket'),
                Response(b'product', mime='text/html'),
            ]
            self.assertEqual(catalog.fetch(PAGE, HOSTS)[0], 'https://www.example.org/public/jacket')
            self.assertEqual(connect.call_count, 2)
            for call in connect.return_value.request.call_args_list:
                self.assertFalse({'Authorization', 'Referer', 'Cookie'} & set(call.kwargs['headers']))
        with patch.object(catalog, 'PublicConnection') as connect:
            connect.return_value.getresponse.return_value = Response(b'forbidden', mime='video/mp4')
            with self.assertRaises(ValueError):
                catalog.fetch(PAGE, HOSTS, image=True)
        with patch.object(catalog, 'PublicConnection') as connect:
            connect.return_value.getresponse.return_value = Response(status=429)
            with self.assertRaises(catalog.RequestError):
                catalog.fetch(PAGE, HOSTS)
            self.assertEqual(connect.call_count, 1)

    def test_body_limits_and_file_headers(self):
        for response in [Response(b'12345'), Response(b'a', **{'Content-Length': '5'}),
                         Response(b'x', **{'Content-Length': '3'}),
                         Response(b'xx', **{'Content-Encoding': 'gzip'})]:
            with self.assertRaises(ValueError):
                catalog.read_limited(response, 4, time.monotonic() + 10)
        self.assertEqual(catalog.dimensions(png(), 'image/png'), (320, 320))
        for data, mime in [(png(), 'image/jpeg'), (b'<svg/>', 'image/png'),
                           (b'RIFF\x00\x00\x00\x00WAVE', 'image/webp')]:
            with self.assertRaises(ValueError):
                catalog.dimensions(data, mime)

    def test_selected_variant_not_navigation_or_other_colors(self):
        html = '''
        <header><img src="/banana.jpg" alt="Product Image"></header>
        <script type="application/ld+json">{"@graph":[
          {"@type":"ProductGroup","name":"Wireless Headphones","hasVariant":[
            {"@type":"Product","color":"Black","url":"/shop#attr=other","image":"/black.png"},
            {"@type":"Product","color":"Forest Green","url":"/shop#attr=selected","image":"/green.png"}]}]}
        </script>
        <div class="gallery">
          <img alt="Product Image" src="/green.png">
          <img alt="side detail" data-src="/earpad.png">
          <img alt="Product Thumbnail" src="/small.jpg">
          <div class="recommended"><img alt="Product Image" src="/shoe.png"></div>
          <img alt="brand logo" src="/brand.png">
        </div>'''
        page = parse(html)
        name, color, rows = catalog.gallery(page, PAGE)
        self.assertEqual((name, color, catalog.category(name)), ('Wireless Headphones', 'Forest Green', 'headphones'))
        self.assertEqual(rows, [('/green.png', 'Product Image'), ('/earpad.png', 'side detail')])
        self.assertEqual(catalog.gallery(page, PAGE.replace('selected', 'other'))[2], [('/black.png', '')])
        self.assertEqual(catalog.role('https://example.org/img.jpg', rows[1][1]), 'detail')

    def test_json_ld_product_identity_alt_and_detail_isolation(self):
        html = '''
        <h1>Test 20L</h1>
        <script type="application/ld+json">{"@graph":[
          {"@type":"Product","url":"/products/unrelated","name":"Other","image":"/other.jpg"},
          {"@type":["Thing","Product"],"url":"/products/test","name":"Test Backpack 20L",
            "image":[{"@type":"ImageObject","contentUrl":"/full/a.png"},
              {"url":"/full/b.png","caption":"Person wearing Test 20L"},
              {"url":"/full/c.png","caption":"Street scene"},
              {"@type":"VideoObject","url":"/movie.mp4"}],"color":"Charcoal"}]}
        </script>
        <div class="pdp__mainImages"><img src="/small/a.png" alt="Test 20L front with logo"></div>
        <div class="feature-card"><img src="/detail.jpg" alt="Test 20L front pocket"></div>
        <div class="feature-card"><img src="/bad-detail.jpg" alt="Test 25L back panel"></div>
        <div class="promotion"><img src="/bad.jpg" alt="Product image"></div>
        <div class="gallery"><img src="/unrelated.jpg" alt="Camera"></div>
        '''
        name, color, rows = catalog.gallery(parse(html), 'https://www.example.org/products/test')
        self.assertEqual((name, color), ('Test Backpack 20L', 'Charcoal'))
        self.assertEqual([src for src, _ in rows], ['/full/a.png', '/full/b.png', '/full/c.png', '/detail.jpg'])
        self.assertEqual([catalog.role(*r) for r in rows], ['product', 'model', 'scene', 'detail'])
        self.assertEqual(rows[0][1], 'Test 20L front with logo')
        with self.assertRaises(ValueError):
            catalog.gallery(parse(html), 'https://www.example.org/collection')
        for name in ['City Backpack 20L', 'Rucksack', 'DAYPACK', '旅行包', '深色通勤双肩包']:
            self.assertEqual(catalog.category(name), 'backpack')
        self.assertEqual(catalog.category('Soft fleece jacket'), 'garment')

    def test_shopify_embedded_json_multiple_colors_and_variant_ids(self):
        url = 'https://www.example.org/products/test-bag'
        cdn = '//cdn.shopify.com/s/files/1/1111/2222/files/'
        product = {
            'title': 'Test Bag', 'handle': 'test-bag',
            'options': ['Size', {'name': 'Colour'}], 'featured_image': cdn + 'red.jpg',
            'variants': [
                {'id': 10, 'option2': 'Red', 'featured_image': {'src': cdn + 'red.jpg'}},
                {'id': 11, 'option2': 'Navy', 'image_id': 33},
            ],
            'images': [
                {'src': cdn + 'red.jpg', 'variant_ids': [10]},
                {'src': '/cdn/shop/files/navy.jpg?v=2', 'id': 33, 'alt': 'Front'},
                {'src': cdn + 'navy-detail.jpg', 'variant_ids': [11], 'alt': 'Zipper detail'},
                {'src': cdn + 'unknown.jpg'},
            ],
            'media': [{'media_type': 'video', 'src': '/movie.mp4', 'variant_ids': [11]}],
        }
        def render(p):
            return parse('<script type="application/json">' + json.dumps({'product': p}) + '</script>')
        page = render(product)
        name, color, rows = catalog.gallery(page, url + '?variant=11')
        self.assertEqual((name, color), ('Test Bag', 'Navy'))
        self.assertEqual(rows, [('/cdn/shop/files/navy.jpg?v=2', 'Front'),
                                (cdn + 'navy-detail.jpg', 'Zipper detail')])
        self.assertEqual(catalog.gallery(page, url + '?color=navy')[2], rows)
        self.assertEqual(catalog.gallery(page, url)[2], [(cdn + 'red.jpg', '')])
        for query in ['?variant=12', '?variant=11&variant=10', '?variant=11&color=red', '?variant=']:
            with self.subTest(query=query), self.assertRaises(ValueError):
                catalog.gallery(page, url + query)
        product['variants'][1].pop('image_id')
        product['images'][2].pop('variant_ids')
        with self.assertRaises(ValueError):
            catalog.gallery(render(product), url + '?variant=11')

    def test_store_routes_only_expand_verified_child_and_preserve_model_reference(self):
        cdn = 'https://cdn.shopify.com/s/files/1/1111/2222/files/'
        hero = cdn + 'aluminum.jpg'
        markup = {'@type': 'Product', 'name': 'Travel Tripod', 'sku': 'AL', 'image': [hero]}
        selected = {'id': 'v1', 'sku': 'AL', 'product': {'id': 'p1'}, 'image': {'url': hero},
                    'selectedOptions': [{'name': 'Tripod Type', 'value': 'Aluminum'}]}
        def image(src, alt=''):
            return {'mediaContentType': 'IMAGE', 'image': {'url': src, 'altText': alt}}
        media = [
            image(cdn + 'folded.jpg', 'Travel Tripod folded'), image(hero, 'Full product'),
            image(cdn + 'close.jpg', 'Bag hanging from the hook'),
            image(cdn + 'usage.jpg', 'Taking photos at the beach'),
            image(cdn + 'kit.jpg', 'Optional kit'), image(cdn + 'extra.jpg', 'Related items'),
            image(cdn.replace('2222', '3333') + 'other.jpg'), image('https://example.org/a.png'),
            image(hero), dict(image(cdn + 'poster.jpg'), mediaContentType='VIDEO')]
        child = {'id': 'p1', 'variants': {'nodes': [dict(selected)]}, 'media': {'nodes': media}}
        sibling = {'id': 'p2', 'media': {'nodes': [image(cdn + 'carbon.jpg')]}}
        root = {'handle': 'test-product', 'title': 'Travel Tripod',
                'childProducts': {'references': {'nodes': [sibling, child]}}}
        route = {'rootProduct': root, 'selectedVariant': selected, 'handle': 'test-product'}

        def render():
            state = {'state': {'loaderData': {'routes/products': route}}}
            html = ('<script type="application/ld+json">' + json.dumps(markup) + '</script>'
                    '<script>window.__remixContext = ' + json.dumps(state) + '; otherCode();</script>'
                    '<div class="feature-card"><img src="/carbon.png" alt="Travel Tripod Carbon"></div>')
            return parse(html)

        page = render()
        _, _, rows = catalog.gallery(page, BASE + '?Tripod+Type=Aluminum')
        self.assertEqual(page.attributes['item_no'], 'AL')
        self.assertEqual([src for src, _ in rows],
                         [hero, cdn + 'folded.jpg', cdn + 'close.jpg', cdn + 'usage.jpg'])
        self.assertEqual([catalog.role(*row) for row in rows], ['product', 'product', 'detail', 'scene'])
        for suffix in ('?Tripod+Type=Carbon+Fiber', '?Tripod+Type=Aluminum&tripod+type=Carbon', '?Tripod+Type='):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                catalog.gallery(page, BASE, requested_url=BASE + suffix)
        for obj, key, replacement in (
                (selected, 'sku', 'CF'), (selected, 'image', {'url': cdn + 'carbon.jpg'}),
                (child['variants'], 'nodes', [selected, {'id': 'v2', 'sku': 'CF'}]),
                (child['variants'], 'nodes', [dict(selected, id='v2')]),
                (child['media'], 'nodes', [image(cdn + 'carbon.jpg')]),
                (root, 'title', 'Other product')):
            with self.subTest(key=key), patch.dict(obj, {key: replacement}):
                self.assertEqual(catalog.gallery(render(), BASE)[2], [(hero, '')])

    def test_shopify_cdn_is_scoped_to_one_merchant_and_rechecked_on_redirect(self):
        first = 'https://cdn.shopify.com/s/files/1/1111/2222/products/front.jpg?v=3'
        second = first.replace('/2222/', '/3333/')
        for bad in [second, first.replace('/products/', '/assets/'), first.replace('/products/', '/files/../'),
                    first.replace('front.jpg', 'movie.mp4'), first.replace('front.jpg', '%252e%252e%252fhi.jpg'),
                    'https://cdn.shopify.com/not-a-product.jpg']:
            with self.subTest(url=bad), patch.object(catalog, 'PublicConnection') as connect:
                connect.return_value.getresponse.return_value = Response(status=302, Location=bad)
                with self.assertRaises(ValueError):
                    catalog.fetch(first, {'cdn.shopify.com'}, True)
                self.assertEqual(connect.call_count, 1)
        urls = [first, second, '/cdn/shop/files/side.png', first.replace('.com/', '.com.fake.org/')]
        markup = {'@type': 'Product', 'name': 'Bag', 'image': urls}
        html = '<script type="application/ld+json">' + json.dumps(markup) + '</script>'
        with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch:
            fetch.side_effect = [
                (BASE, html.encode(), 'text/html'),
                (first, png(2), 'image/png'),
                ('https://www.example.org/cdn/shop/files/side.png', png(4), 'image/png'),
            ]
            result = catalog.discover(BASE, out)
            self.assertEqual([r['url'] for r in result['images']], [first, fetch.call_args.args[0]])
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(fetch.call_args_list[1].args[1], {'cdn.shopify.com'})

    def test_open_graph_and_unconfirmed_selection(self):
        markup = '''
        <meta property="og:type" content="product">
        <meta property="og:title" content="Office Backpack">
        <meta property="product:color" content="Black">
        <meta property="og:image" content="http://www.example.org/image.jpg">
        <meta property="og:image:secure_url" content="https://www.example.org/image.jpg">
        <meta property="og:image:alt" content="Front">
        <meta property="og:image" content="/side.jpg"><meta property="og:image:alt" content="Side">
        '''
        name, color, rows = catalog.gallery(parse(markup), BASE)
        self.assertEqual((name, color), ('Office Backpack', 'Black'))
        self.assertEqual(rows, [('https://www.example.org/image.jpg', 'Front'), ('/side.jpg', 'Side')])
        with self.assertRaises(ValueError):
            catalog.gallery(parse(markup), BASE + '?color=white')
        with self.assertRaises(ValueError):
            catalog.gallery(parse(markup.replace('content="product"', 'content="article"')), BASE)
        with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch:
            fetch.return_value = (BASE, markup.encode(), 'text/html')
            with self.assertRaises(ValueError):
                catalog.discover(BASE + '?variant=3', out)
            self.assertEqual(fetch.call_count, 1)

    def test_choose_matching_size_and_color_and_skip_accessories_before_fetch(self):
        product = {
            '@type': 'ProductGroup', 'name': 'Metro Frame',
            'additionalProperty': [{'name': 'Product dimensions', 'value': ['41 x 21 x 36 cm']}],
            'hasVariant': [
                {'size': 'S', 'color': 'Blue', 'image': '/small.png'},
                {'size': {'name': 'M'}, 'color': 'Blue', 'sku': 123, 'image': [
                    {'url': '/front.png', 'caption': 'Metro Frame M in blue, front view'},
                    {'url': '/kit.png', 'caption': 'Metro Frame M with extra wheels and grip attached'},
                    {'url': '/mixed.png', 'caption': 'Detail of Metro Frame M and Metro Frame L'},
                    {'url': '/wrong.png', 'caption': 'Metro Frame in yellow'},
                    {'url': '/shared.png', 'caption': 'Metro Frame M/L'},
                    {'url': '/extra.png', 'caption': 'Optional strap sold separately'},
                    {'url': '/side.png', 'caption': 'Side view of Metro Frame M and rear panel'},
                    {'url': '/usage.png', 'caption': 'Metro Frame mounted on a car'},
                    {'url': '/action.png', 'caption': 'Kneeling person operating Metro Frame'},
                    {'url': '/switch.png', 'caption': 'Hand pressing the red switch'},
                ]},
                {'size': 'M', 'color': 'Yellow', 'image': '/other.png'},
            ],
        }
        html = '<script type="application/ld+json">' + json.dumps(product) + '</script>'
        def fake(url, hosts, image, limit):
            if not image:
                return url, html.encode(), 'text/html'
            return url, png(sum(url.encode()) % 256), 'image/png'
        with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch', side_effect=fake) as get:
            p = catalog.discover(BASE + '?color=blue&size=M', out)
            self.assertEqual((p['color'], p['size'], p['item_no'], p['dimensions']),
                             ('Blue', 'M', '123', '41 x 21 x 36 cm'))
            self.assertEqual(get.call_count, 6)
            self.assertEqual([(r['role'], r['view']) for r in p['images']], [
                ('product', 'front'), ('product', 'side'), ('detail', 'usage'),
                ('scene', 'lifestyle'), ('detail', 'closeup')])
        with self.assertRaises(ValueError):
            catalog.gallery(parse(html), BASE + '?color=blue&size=L')

    def test_exclude_mixed_siblings_but_allow_kit_itself_as_a_product(self):
        self.assertTrue(catalog.same_item('Field Stand M', '', 'Front view of Field Stand M'))
        self.assertFalse(catalog.same_item('Field Stand M', '', 'Field Stand L next to Field Stand M'))
        self.assertFalse(catalog.same_item('Field Stand', '', 'Field Stand plus optional headrest kit'))
        self.assertTrue(catalog.same_item('Headrest Kit', '', 'Headrest kit, front view'))
        self.assertEqual(catalog.size_suffix('Field Stand XL'), 'XL')
        self.assertEqual(catalog.size_suffix('Field Stand MK2'), '')
        self.assertEqual(catalog.role('/sample.jpg', 'Person securing the frame in a garage'), 'scene')
        self.assertEqual(catalog.role('/sample.jpg', 'A pet sitting by a window'), 'scene')
        self.assertEqual(catalog.role('/sample.jpg', 'A worker loads an open compartment'), 'scene')
        self.assertEqual(catalog.role('/sample.jpg', 'An arm attached to a white bicycle'), 'detail')
        self.assertEqual(catalog.role('/sample.jpg', 'Full product with frame and clamp'), 'product')

    def test_lifestyle_and_details_retain_space_in_large_gallery(self):
        cover = ('/cover.jpg', 'Front view')
        scene = ('/scene.jpg', 'Person using the controls')
        detail = ('/close.jpg', 'Hands adjusting a dial')
        rows = [cover] + [('/%s.jpg' % i, 'Side view') for i in range(25)] + [scene, detail]
        candidates = catalog.prioritize(rows)[:catalog.MAX_IMAGES]
        self.assertEqual(candidates[0], cover)
        self.assertIn(scene, candidates)
        self.assertIn(detail, candidates)

    def test_unconfirmed_gallery_and_separate_variant_records(self):
        html = '<h1>Bag</h1><div class="gallery"><img src="/a.jpg"></div>'
        with self.assertRaises(ValueError):
            catalog.gallery(parse(html), BASE + '?variant=2')
        products = [
            {'@type': 'Product', 'name': 'Bag', 'color': c, 'url': BASE + '?variant=' + i,
             'image': '/photo?id=' + i}
            for i, c in [('1', 'Grey'), ('2', 'Blue')]
        ]
        html += '<script type="application/ld+json">' + json.dumps(products) + '</script>'
        name, color, rows = catalog.gallery(parse(html), BASE + '?variant=2')
        self.assertEqual((name, color, rows), ('Bag', 'Blue', [('/photo?id=2', '')]))
        self.assertNotEqual(catalog.identity('/photo?id=1', BASE), catalog.identity('/photo?id=2', BASE))
        self.assertEqual(catalog.identity('/a.png?width=160', BASE), catalog.identity('/a.png', BASE))
        with self.assertRaises(ValueError):
            catalog.gallery(parse(html), BASE)

    def test_direct_brand_review_images_are_an_independent_input(self):
        a = 'https://images.example.org/pack.png'
        b = 'https://www.example.org/pack-detail.png'
        with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch:
            fetch.side_effect = [(a, png(1), 'image/png'), (b, png(2), 'image/png')]
            result = catalog.discover(BASE, out, images=[a, b], name='Daypack', color='Black')
            self.assertEqual(result['url'], BASE)
            self.assertEqual((result['name'], result['color']), ('Daypack', 'Black'))
            self.assertEqual([i['role'] for i in result['images']], ['product', 'detail'])
            self.assertFalse(result['commercial_authorization'])
            self.assertEqual([c.args[0] for c in fetch.call_args_list], [a, b])
            self.assertTrue(all(c.args[2] for c in fetch.call_args_list))
        with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch:
            fetch.return_value = (a, png(), 'image/png')
            result = catalog.discover(a, out)
            self.assertEqual(result['name'], '待核对商品图')
            self.assertEqual(result['images'][0]['url'], a)
            self.assertEqual(fetch.call_count, 1)
        for bad in ['https://other.example.com/other.jpg', 'https://www.example.org/video.mp4',
                    'https://www.example.org/image.png?token=secret', 'http://www.example.org/pack.jpg']:
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch:
                with self.assertRaises(ValueError):
                    catalog.discover(BASE, out, images=[a, bad])
                fetch.assert_not_called()

    def test_maintenance_and_blocked_pages_do_not_trigger_alternate_requests(self):
        for effect in [catalog.RequestError(403), catalog.RequestError(429),
                       (BASE, b'<h1>Maintenance</h1>', 'text/html')]:
            with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch:
                if isinstance(effect, Exception):
                    fetch.side_effect = effect
                else:
                    fetch.return_value = effect
                with self.assertRaises(ValueError):
                    catalog.discover(BASE, out)
                self.assertEqual(fetch.call_count, 1)
                self.assertFalse((Path(out) / 'product.json').exists())

    def test_retry_only_one_interrupted_get_within_time_budget(self):
        image = 'https://www.example.org/pack.png'
        with tempfile.TemporaryDirectory() as out, patch.object(catalog, 'fetch') as fetch, patch('time.sleep'):
            fetch.side_effect = [TimeoutError(), (image, png(), 'image/png')]
            result = catalog.discover(image, out)
            self.assertEqual(result['images'][0]['url'], image)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(fetch.call_args_list[0], fetch.call_args_list[1])
        for error, age, attempts in [(ConnectionResetError(), 0, 2), (TimeoutError(), 120, 1),
                                     (catalog.RequestError(429), 0, 1), (catalog.RequestError(403), 0, 1),
                                     (ValueError('invalid'), 0, 1)]:
            with self.subTest(error=error), patch.object(catalog, 'fetch', side_effect=error) as fetch, patch('time.sleep'):
                with self.assertRaises(type(error)):
                    catalog.read_public(image, HOSTS, time.monotonic() - age, True)
                self.assertEqual(fetch.call_count, attempts)

    def test_files_local_only_no_third_party_media_and_duplicates(self):
        sources = ['/a.webp', '/copy.png', '/tiny.png', '/video.mp4', '/sound.mp3',
                   'https://unknown.example.net/unrelated.jpg', '/logo.png', '/signed.png?token=fake']
        html = '<h1>Orange Shirt</h1><div class="gallery">' + ''.join(
            '<img alt="worn by model" src="%s">' % src for src in sources) + '</div>'
        def mock(url, hosts, image=False, limit=0):
            if not image:
                return url, html.encode(), 'text/html'
            return url, png(size=64 if 'tiny' in url else 320), 'image/png'
        with tempfile.TemporaryDirectory() as root, patch.object(catalog, 'fetch', side_effect=mock) as get:
            out = Path(root)
            manifest = catalog.discover(BASE, out)
            self.assertEqual(get.call_count, 4)
            self.assertEqual(json.loads((out/'product.json').read_text()), manifest)
            self.assertFalse(manifest['commercial_authorization'])
            self.assertEqual(len(manifest['images']), 1)
            image = manifest['images'][0]
            self.assertEqual(image['role'], 'model')
            self.assertTrue(image['file'].endswith('.png'))
            self.assertEqual((out/image['file']).read_bytes(), png())
            self.assertEqual(image['url'], 'https://www.example.org/a.webp')

    def test_number_cap_and_no_fabricated_results(self):
        source = '<h1>Camera</h1><div class="gallery">' + ''.join(
            '<img src="/%s.jpg">' % i for i in range(45)) + '</div>'
        def mock(url, hosts, image=False, limit=0):
            return (url, png(int(url.rsplit('/', 1)[1][:-4])), 'image/png') if image else (
                url, source.encode(), 'text/html')
        with tempfile.TemporaryDirectory() as dest, patch.object(catalog, 'fetch', side_effect=mock):
            report = catalog.discover(BASE, dest)
            self.assertEqual(len(report['images']), catalog.MAX_IMAGES)
        with tempfile.TemporaryDirectory() as dest, patch.object(catalog, 'fetch', return_value=(PAGE, b'<h1>Access denied</h1>', 'text/html')):
            with self.assertRaises(ValueError):
                catalog.discover(PAGE, dest)
            self.assertFalse((Path(dest)/'product.json').exists())


if __name__ == '__main__':
    unittest.main()
