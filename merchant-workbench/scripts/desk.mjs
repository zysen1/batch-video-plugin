// The desktop host signs relative HTML resources. Keep one synchronous entry
// with no dynamic imports, runtime fetches, font dependencies or model decoders.
import { build, transform } from 'esbuild'
import { readFile, writeFile, mkdir, rm } from 'node:fs/promises'
import sharp from 'sharp'
const out = 'desk-build/'
await Promise.all([mkdir(out, { recursive: true }), mkdir('交付', { recursive: true })])
const art = {}
for (const key of ['cover', 'drift', 'dive', 'camp', 'splash', 'rocket', 'angle', 'hero']) {
  const product = key === 'angle' || key === 'hero'
  const img = sharp(product ? 'data/thumbnails/' + key + '.png' : 'public/art/' + key + '.jpg')
  const compressed = await img
    .resize({
      width: key === 'cover' ? 1240 : product ? 290 : 460,
      withoutEnlargement: true,
    })
    .webp({ quality: key === 'cover' ? 76 : 70 })
    .toBuffer()
  art[key] = 'data:image/webp;base64,' + compressed.toString('base64')
}
art.sample =
  'data:video/mp4;base64,' + (await readFile('public/renders/sample-silent.mp4')).toString('base64')
art.sampleFrames =
  'data:image/webp;base64,' + (await readFile('public/renders/sample-frames.webp')).toString('base64')
const { outputFiles } = await build({
  entryPoints: ['src/Desk.jsx'],
  bundle: true,
  minify: true,
  charset: 'utf8',
  target: ['chrome110', 'safari16'],
  write: false,
  legalComments: 'none',
  format: 'iife',
  platform: 'browser',
  jsx: 'automatic',
  define: {
    'process.env.NODE_ENV': '"production"',
    __DESK_MEDIA__: JSON.stringify(art),
  },
})
const js = outputFiles[0].text
const sheets = await Promise.all(
  ['desk', 'reviseForm'].map((name) => readFile('src/' + name + '.css', 'utf8')),
)
const css = (await transform(sheets.join('\n'), { loader: 'css', minify: true })).code
const header =
  '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>跨境营销 · 创作台</title><style>' +
  css +
  '</style></head><body><div id="desk"><main class="boot"><strong>跨境营销</strong><p>在豆包输入框发送一条商品链接，即可制作 TikTok 和 YouTube Shorts 短片。</p></main></div>'
const tail = '</body></html>'
// Bundle the script directly so first paint and initialization need no
// separately signed CDN asset. The preview and imported homepage are identical.
const html = header + '<script>' + js.replace(/<\/script/gi, '<\\/script') + '</script>' + tail
await rm(out + 'desk.js', { force: true })
await writeFile(out + 'index.html', html)
await writeFile('交付/跨境营销·创作台.html', html)
console.log('Desktop workbench · single HTML ·', Buffer.byteLength(html), 'bytes')
