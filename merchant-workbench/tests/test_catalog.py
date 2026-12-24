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


PAGE = 'https://www.example.org/products/mens-jacket?color=237'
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
            {"@type":"Product","color":"Black","url":"/shop#attr=238","image":"/black.png"},
            {"@type":"Product","color":"Forest Green","url":"/shop#attr=237","image":"/green.png"}]}]}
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
        self.assertEqual(catalog.gallery(page, PAGE.replace('237', '238'))[2], [('/black.png', '')])
        self.assertEqual(catalog.role('https://example.org/img.jpg', rows[1][1]), 'detail')

    def test_exact_style_and_color_only_for_public_brand_gallery(self):
        original = 'https://www.patagonia.com/product/mens-better-sweater-fleece-jacket/25528.html?dwvar_25528_color=STH'
        name, color, rows = catalog.patagonia_gallery(original)
        self.assertEqual(catalog.category(name), 'garment')
        self.assertEqual(color, 'Stonewash')
        self.assertTrue(all('/25528_STH' in url and url.startswith('https://dis.patagonia.com/') for url, _ in rows))
        self.assertEqual([catalog.role(*row) for row in rows], ['product', 'model', 'model', 'model'])
        for url in [original.replace('patagonia.com', 'example.org'), original.split('?')[0],
                    original.replace('25528_color', '12345_color'), original.replace('STH', '../BLK')]:
            with self.assertRaises(ValueError):
                catalog.patagonia_gallery(url)

    def test_verified_roles_use_specific_fairbuds_asset_ids_not_index_or_other_products(self):
        page = 'https://www.fairphone.com/shop/buy-fairbuds-xl-1968?color=237'
        template = 'https://www.fairphone.com/web/image/product.image/{}/image_1920/fairbuds-xl-headphones-{}.webp'
        for media_id, number, expected in [
            (890, 1, 'product'), (892, 3, 'detail'), (893, 4, 'detail'),
            (902, 7, 'scene'), (903, 8, 'model'), (904, 9, 'model'), (905, 10, 'model'),
            (905, 9, 'product'), (907, 10, 'product'),
        ]:
            url = template.format(media_id, number)
            self.assertEqual(catalog.role(url, 'Product Image', page), expected)
            for other in [page.replace('237', '238'), page.replace('1968', '2020'), PAGE]:
                self.assertEqual(catalog.role(url, 'Product Image', other), 'product')
            self.assertEqual(catalog.role(url.replace('fairphone.com', 'example.org'), '', page), 'product')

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
            manifest = catalog.discover(PAGE, out)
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
            report = catalog.discover(PAGE, dest)
            self.assertEqual(len(report['images']), catalog.MAX_IMAGES)
        with tempfile.TemporaryDirectory() as dest, patch.object(catalog, 'fetch', return_value=(PAGE, b'<h1>Access denied</h1>', 'text/html')):
            with self.assertRaises(ValueError):
                catalog.discover(PAGE, dest)
            self.assertFalse((Path(dest)/'product.json').exists())


if __name__ == '__main__':
    unittest.main()
