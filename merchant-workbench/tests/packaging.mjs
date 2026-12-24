// Run offline against the real Studio component and packed production GLBs.
// OUTPUT=/tmp/studio-preview node tests/packaging.mjs
import { chromium } from '@playwright/test'
import { build } from 'esbuild'
import { readFile, mkdir, mkdtemp, writeFile } from 'node:fs/promises'
import { resolve, join } from 'node:path'
import { tmpdir } from 'node:os'
import { gzipSync } from 'node:zlib'
import assert from 'node:assert/strict'
import sharp from 'sharp'

const root = process.env.OUTPUT || (await mkdtemp(join(tmpdir(), 'studio-')))
await mkdir(root, { recursive: true })
const assets = {}
for (const name of ['can', 'box', 'vela']) {
  const raw = await readFile('public/renders/' + name + '.glb')
  assets[name + '.glb'] = Buffer.concat([Buffer.from([1]), gzipSync(raw)]).toString('base64')
}
const result = await build({
  stdin: {
    loader: 'jsx',
    resolveDir: resolve('.'),
    contents: `
    import React from 'react'
    import {createRoot} from 'react-dom/client'
    import Studio,{sceneProduct} from './src/Studio.jsx'
    import {sceneFrame} from './src/motion.js'
    import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
    import {Box3,Vector3} from 'three'
    const root=createRoot(document.querySelector('main'))
    const product={id:'p1',name:'易拉罐',brand:'NOVA',sku:'SKU-A'}
    window.notes=[]
    window.mount=(key='a',recipe=null)=>root.render(<Studio key={key} product={product}
      onRecipe={value=>window.recipe=value}
      save={async(name,type,bytes)=>{
        if(name.endsWith('.glb')) {
          const view=new DataView(bytes.buffer)
          const gltf=JSON.parse(new TextDecoder().decode(bytes.slice(20,20+view.getUint32(12,true))))
          const {scene}=await new GLTFLoader().parseAsync(bytes.buffer,'')
          scene.traverse(o=>{
            if(o.material?.name!=='Label ink')return
            const c=document.createElement('canvas')
            c.width=c.height=32
            const g=c.getContext('2d')
            g.drawImage(o.material.map.image,0,0,32,32)
            window.labelPixel=Array.from(g.getImageData(16,16,1,1).data)
          })
          window.glb={images:gltf.images, nodes:gltf.nodes.map(n=>n.name), names:gltf.materials.map(m=>m.name),
            size:new Box3().setFromObject(scene).getSize(new Vector3()).toArray()}
        }
        if(name.endsWith('.png')) {
          const img=await createImageBitmap(new Blob([bytes],{type}))
          window.png=[img.width,img.height]
          img.close()
        }
      }}
      toast={text=>window.notes.push(text)}
      useSpin={(frames,recipe)=>window.clip={frames,recipe}} recipe={recipe}
    />)
    window.auto=async(recipe)=>await sceneProduct({...product,brand:''},recipe)
    window.landing=async(src)=>{
      const c=document.createElement('canvas'),img=new Image()
      c.width=360
      c.height=640
      img.src=src
      await img.decode()
      sceneFrame(c.getContext('2d'),[img],img,{scene:'rocket',seconds:6},5.7,360,640)
      return c.toDataURL()
    }
    window.abortAuto=async()=>{
      const c=new AbortController()
      try{await sceneProduct(product,null,()=>c.abort(),c.signal)}catch(e){return e.name}
    }
    window.mount()
  `,
  },
  define: { 'process.env.NODE_ENV': '"production"' },
  bundle: true,
  write: false,
  outdir: root,
  minify: true,
})
const b = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const p = await b.newPage({ viewport: { width: 920, height: 755 } })
  const errors = []
  p.on('pageerror', (e) => {
    console.error(e.message)
    errors.push(e.message)
  })
  await p.route('**/*', (route) => route.abort())
  await p.setContent('<body class="host"><main style="padding:12px"></main></body>')
  for (const sheet of ['src/style.css', 'src/workshop.css']) await p.addStyleTag({ path: sheet })
  await p.evaluate((assets) => (window.MERCHANT = assets), assets)
  for (const file of result.outputFiles) {
    if (file.path.endsWith('.css')) await p.addStyleTag({ content: file.text })
    else await p.addScriptTag({ content: file.text })
  }
  const button = (name) => p.getByRole('button', { name, exact: true })
  const click = (name) => button(name).click()
  const ready = async () => {
    await p.waitForFunction(() => document.querySelector('.ts-export button:enabled'))
    await p.evaluate(() => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))))
  }
  async function screenshot(name) {
    await ready()
    await p.screenshot({ path: join(root, name + '.png'), fullPage: true })
    assert.ok(
      await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      name + ' overflow',
    )
  }
  const palette = async (src = '') =>
    p.evaluate(async (url) => {
      const canvas = document.createElement('canvas')
      if (url) {
        const image = new Image()
        image.src = url
        await image.decode()
        canvas.width = image.width
        canvas.height = image.height
        canvas.getContext('2d').drawImage(image, 0, 0)
      }
      const c = url ? canvas : document.querySelector('.ts-scene canvas')
      const data = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
      let orange = 0,
        pink = 0,
        ink = 0,
        empty = 0
      for (let i = 0; i < data.length; i += 4) {
        const [r, g, b, a] = [data[i], data[i + 1], data[i + 2], data[i + 3]]
        if (!a) empty++
        if (r > 153 && r - g > 68 && r - b > 87) orange++
        if (r > 112 && r - g > 75 && b > 111) pink++
        if (a > 180 && b > r + 13 && r < 110) ink++
      }
      return { orange, pink, ink, empty }
    }, src)
  await screenshot('01-can')
  const can = await palette()
  console.log('can pixels', can)
  assert.ok(can.orange > 1500 && can.ink > 1000)
  await click('素色')
  await ready()
  assert.ok((await palette()).orange < 30)
  await click('流线')
  await click('选择颜色 #15334B')
  await p.getByLabel('品牌字样').fill('山丘')
  await p.getByLabel('总高 mm').fill('161')
  await click('正面')
  await screenshot('02-wave')
  await p.evaluate(() => window.mount('reopen', window.recipe))
  await ready()
  assert.equal(await p.getByLabel('品牌字样').inputValue(), '山丘')
  assert.equal(await p.getByLabel('总高 mm').inputValue(), '161')
  for (const name of ['流线', '正面', '选择颜色 #15334B'])
    assert.equal(await button(name).getAttribute('aria-pressed'), 'true')
  await click('模型 GLB')
  await p.waitForFunction(() => window.glb)
  const model = await p.evaluate(() => window.glb)
  console.log('model dimensions', model.size)
  assert.ok(Math.abs(model.size[1] - 0.161) < 0.001)
  assert.ok(model.images?.[0]?.bufferView >= 0 && !model.images[0].uri)
  assert.ok(
    model.names.includes('Label ink') && !model.nodes.some((x) => /VELA|Capacity|Volume|Peel/.test(x)),
  )
  await click('透明 PNG')
  await p.waitForFunction(() => window.png)
  assert.deepEqual(await p.evaluate(() => window.png), [1600, 1600])
  await click('包装纸盒')
  await screenshot('03-box')
  await click('户外水壶')
  await screenshot('04-bottle')
  await click('易拉罐')
  await click('恢复默认')
  const label = await sharp({ create: { width: 224, height: 380, channels: 4, background: '#e200ca' } })
    .png()
    .toBuffer()
  await p
    .getByLabel('上传包装标签')
    .setInputFiles({ name: 'label.png', mimeType: 'image/png', buffer: label })
  await p.getByRole('button', { name: '移除标签' }).waitFor()
  await screenshot('05-custom')
  assert.ok((await palette()).pink > 8000)
  await p.evaluate(() => {
    window.glb = null
    window.labelPixel = null
  })
  await click('模型 GLB')
  await p.waitForFunction(() => window.glb)
  const [r, g, blue] = await p.evaluate(() => window.labelPixel)
  assert.ok(r > 190 && g < 50 && blue > 165)
  await p.evaluate(() => window.mount('label', window.recipe))
  await ready()
  assert.ok((await palette()).pink > 8000)
  await click('生成旋转短片')
  await p.waitForFunction(() => window.clip, undefined, { timeout: 60000 })
  assert.equal(await p.evaluate(() => window.clip.frames.length), 48)
  assert.ok((await palette(await p.evaluate(() => window.clip.frames[0]))).pink > 8000)
  const clip = await p.evaluate(() => window.landing(window.clip.frames[0]))
  assert.ok((await palette(clip)).pink > 6000)
  await writeFile(join(root, '07-landing.png'), Buffer.from(clip.split(',')[1], 'base64'))
  await click('移除标签')
  await p.setViewportSize({ width: 355, height: 790 })
  await screenshot('06-mobile')
  const auto = await p.evaluate(async () => {
    const { frames } = await window.auto()
    return [frames.length, frames[0], frames[24]]
  })
  assert.equal(auto[0], 48)
  const noBrand = await p.evaluate((src) => window.landing(src), auto[1])
  await writeFile(join(root, '08-auto.png'), Buffer.from(noBrand.split(',')[1], 'base64'))
  for (const frame of auto.slice(1)) {
    const counts = await palette(frame)
    assert.ok(counts.orange > 1800 && counts.empty > 150000)
  }
  assert.equal(await p.evaluate(() => window.abortAuto()), 'AbortError')
  assert.deepEqual(await p.evaluate(() => window.notes), [])
  assert.deepEqual(errors, [])
  console.log('PASS · Studio + GLB + PNG + custom print + persistence + auto spin + cancel', root)
} finally {
  await b.close()
}
