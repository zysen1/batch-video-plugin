import { build } from 'vite'
import { readFile, writeFile, readdir, mkdir, copyFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { gzipSync } from 'node:zlib'
import sharp from 'sharp'
const dest = 'native-build/'
await build({
  publicDir: false,
  define: { 'process.env.NODE_ENV': '"production"' },
  build: {
    outDir: dest,
    emptyOutDir: true,
    assetsInlineLimit: 0,
    cssCodeSplit: false,
    minify: 'esbuild',
    lib: {
      entry: 'src/main.jsx',
      name: 'MerchantApp',
      formats: ['iife'],
      fileName: () => 'app.js',
      cssFileName: 'style',
    },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
})
const art = 'public/art/',
  ren = 'public/renders/'
const scripts = [],
  inline = []
const gallery = {turn:'data:image/gif;base64,'+(await readFile(art+'turn.gif')).toString('base64')}
gallery.burst=(await readFile('public/burst.mp3')).toString('base64')

for (const name of (await readdir(art)).filter((x) => x.endsWith('.jpg')&&x!=='cover.jpg')) {
  const src = art + name
  const compressed = await sharp(src)
    .resize({ width: name === 'cover.jpg' ? 1480 : 640, withoutEnlargement: true })
    .webp({ quality: 85 })
    .toBuffer()
  gallery[name.split('.')[0]] = 'data:image/webp;base64,' + compressed.toString('base64')
}
gallery.launch=await Promise.all((await readdir('public/launch/')).filter(n=>n.endsWith('.webp')).sort().map(async n=>'data:image/webp;base64,'+(await readFile('public/launch/'+n)).toString('base64')))
gallery.launch.push('data:image/jpeg;base64,'+(await readFile('public/launch/empty.jpg')).toString('base64'))
const media = [
  'vela.glb',
  'can.glb',
  'box.glb',
  'vela.blend',
  'can.blend',
  'box.blend',
  'front.png',
  'angle.png',
  'detail.png',
  'coral.png',
  'sage.png',
  'hero.png',
]
for (const name of media) {
  const src = name.endsWith('.png') ? 'data/thumbnails/' + name : ren + name
  if (!existsSync(src)) throw Error('缺少素材 ' + src)
  let body = await readFile(src)
  if (name.endsWith('.png')) body = await sharp(body).webp({ quality: 90, alphaQuality: 100 }).toBuffer()
  if (name.endsWith('.glb')) {
    // Byte-plane shuffling makes neighboring float components compressible.
    // Prefix the stride so decoding can restore the original GLB exactly.
    const stride = name === 'can.glb' ? 4 : 12
    const shuffled = Buffer.allocUnsafe(body.length)
    let pos = 0
    for (let offset = 0; offset < stride; offset++)
      for (let i = offset; i < body.length; i += stride) shuffled[pos++] = body[i]
    body = Buffer.concat([Buffer.from([stride]), gzipSync(shuffled, { level: 9 })])
  }
  const code =
    'window.MERCHANT=window.MERCHANT||{};window.MERCHANT[' +
    JSON.stringify(name) +
    ']="' +
    body.toString('base64') +
    '";'
  const filename = 'media-' + name.replace('.', '-') + '.js'
  if (code.length > 2000000) throw Error('Asset too large: ' + name)
  await writeFile(dest + filename, code)
  scripts.push(filename)
  inline.push(code)
}
// Keep a portable copy of the same code and original application assets. No
// requests for host-owned file URLs, and no customer data in the release bundle.
const css = await readFile(dest + 'style.css', 'utf8')
const graphics = 'window.MERCHANT_ART=' + JSON.stringify(gallery) + ';'
const appCode =
  'window.MERCHANT_BOOT=function merchantBoot(){\n' +
  (await readFile(dest + 'app.js', 'utf8')) +
  '\n};window.MERCHANT_BOOT();'
await writeFile(dest + 'app.js', appCode)
await writeFile(dest + 'design.js', graphics + 'window.MERCHANT_THEME=' + JSON.stringify(css) + ';')
scripts.unshift('design.js')
inline.unshift(graphics + 'window.MERCHANT_THEME=document.querySelector("style").textContent;')
const header =
  '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>跨境电商海外营销工作台</title>'
const body = '</head><body><div id="root"></div>'
const end = '</body></html>'
await writeFile(
  dest + 'index.html',
  header +
    '<link rel="stylesheet" href="./style.css">' +
    body +
    [...scripts, 'app.js'].map((n) => '<script defer src="./' + n + '"></script>').join('') +
    end,
)
await mkdir('交付', { recursive: true })
await writeFile(
  '交付/跨境营销工作台预览.html',
  header +
    '<style>' +
    (await readFile(dest + 'style.css', 'utf8')) +
    '</style>' +
    body +
    '<script>' +
    inline.join('\n') +
    (await readFile(dest + 'app.js', 'utf8')).replace(/<\/script>/gi, '<\\/script>') +
    '</script>' +
    end,
)
await import('./desk.mjs')
execFileSync('python3', ['doubao/package.py'], { stdio: 'inherit' })
await copyFile('doubao/merchant-workbench.zip', '交付/跨境电商海外营销工作台.zip')
