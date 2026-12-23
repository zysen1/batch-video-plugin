"""End-to-end tests. Run with Python 3 and Blender 4.5 or bpy installed."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

SCRIPT = Path(__file__).with_name('merchant.py').resolve()


def png_chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))


def label_file(path):
    # Half-transparent test art, generated locally without an image library.
    row = b'\0' + bytes([18, 30, 76, 255])*24 + bytes([255, 102, 23, 120])*24
    path.write_bytes(b'\x89PNG\r\n\x1a\n' +
                     png_chunk(b'IHDR',struct.pack('>2I5B',48,60,8,6,0,0,0)) +
                     png_chunk(b'IDAT',zlib.compress(row*60)) + png_chunk(b'IEND',b''))


class ProductTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work = Path(td.name)
        self.out = self.work/'样品 01'
        self.label = self.work/'标签.png'
        label_file(self.label)

    def invoke(self, *params, ok=True):
        result = subprocess.run([sys.executable, str(SCRIPT),'--out',str(self.out),
                                 '--size','160','--samples','2', *map(str,params)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=240)
        msg = result.stdout.decode('utf-8',errors='replace')[-1800:]
        self.assertEqual(result.returncode == 0, ok, msg)
        if ok:
            self.assertTrue((self.out/'recipe.json').exists(), msg)
        return msg

    def verify_product(self, template, label=False, n=0):
        meta = json.loads((self.out/'recipe.json').read_text(encoding='utf-8'))
        self.assertEqual(meta['template'], template)
        self.assertEqual(meta['frames'], n)
        self.assertEqual(meta['label'],self.label.name if label else None)
        self.assertGreater((self.out/'product.blend').stat().st_size, 5000)
        data = (self.out/'product.glb').read_bytes()
        signature, version, length, size, code = struct.unpack('<4sIII4s',data[:20])
        self.assertEqual((signature,version,length,code),(b'glTF',2,len(data),b'JSON'))
        model = json.loads(data[20:20+size])
        self.assertGreaterEqual(len(model['meshes']), 4)
        self.assertTrue(all('uri' not in b for b in model['buffers']))
        if label:
            image = model['images'][0]
            self.assertIn('bufferView',image)
            self.assertEqual(image['mimeType'], 'image/png')
            self.assertTrue(any('TEXCOORD_0' in p['attributes']
                                for m in model['meshes'] for p in m['primitives']))
        else:
            self.assertIn('Brand',[o.get('name') for o in model['nodes']])
        expected = ['front','angle','back'] + [f'frames/{i:04d}' for i in range(n)]
        rendered = [(self.out/(name+'.png')).read_bytes() for name in expected]
        self.assertEqual(len(set(rendered)),len(rendered))
        for png in rendered:
            self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack('>IIBB',png[16:26]),(160,160,8,6))
            self.assertTrue(png.endswith(png_chunk(b'IEND',b'')))
        return meta

    def test_can_with_wrap_and_frames(self):
        self.invoke('--template','can','--label',self.label,'--wrap','--frames',3,'--roll',12)
        self.verify_product('can',True,3)

    def test_bottle_with_brand(self):
        self.invoke('--template','bottle','--brand','NOVA','--color','#3344DD','--height',181)
        self.assertEqual(self.verify_product('bottle')['height'],181)

    def test_box_with_front_art(self):
        self.invoke('--template','box','--label',self.label,'--depth',62,'--width',78)
        self.assertEqual(self.verify_product('box',True)['depth'],62)

    def test_invalid_inputs_and_overwrite(self):
        for opts in [('--width','nan'), ('--size',127), ('--frames',1), ('--brand','a\nb'),
                     ('--color','red'), ('--label', self.work/'missing.jpg'),
                     ('--template','box','--wrap','--label',self.label)]:
            with self.subTest(opts=opts):
                self.invoke(*opts, ok=False)
                self.assertFalse(self.out.exists())
        self.out.mkdir()
        keep = self.out/'front.png'
        keep.write_bytes(b'keep')
        self.invoke(ok=False)
        self.assertEqual(keep.read_bytes(), b'keep')


if __name__=='__main__':
    unittest.main(verbosity=2)

