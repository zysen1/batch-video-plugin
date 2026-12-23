// Offline integration test. Every request is intercepted. No Doubao account,
// real background service, API keys, actual posting or file downloads.
import { build } from 'esbuild'
import { chromium } from '@playwright/test'
import { strict as assert } from 'node:assert'
import fs from 'node:fs'
import { dirname, join, resolve, extname, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const dir = dirname(fileURLToPath(import.meta.url))
const web = join(dir, 'merchant-workbench/com.doubao/workbench/web')
const testApp = process.argv.includes('--app')
const hostOrigin = 'https://host.test'
const appOrigin = 'https://marketing.test'
const hostSource = `
import { AppBridge, PostMessageTransport } from '@modelcontextprotocol/ext-apps/app-bridge'
import { EmptyResultSchema } from '@modelcontextprotocol/sdk/types.js'
const view = document.querySelector('iframe')
window.events = []
const caps = {openLinks:{}, downloadFile:{}, message:{text:{}}}
if(location.search!=='?text')caps.message.image={}
const bridge = new AppBridge(null, {name:'Merchant-Offline-Host',version:'1.0.0'}, caps,
  {hostContext:{theme:'light',platform:'web',displayMode:'fullscreen'}})
window.bridge = bridge
bridge.oninitialized = () => {window.ready=true}
bridge.onmessage = async m => {
  events.push(['message',m])
  return {_meta:{'doubao/message':{status:window.nextStatus||'submitted'}}}
}
bridge.onopenlink = async arg => { events.push(['open',arg.url]); return {} }
bridge.ondownloadfile = async arg => { events.push(['save',arg.contents[0].resource]); return {} }
window.ping = () => bridge.request({method:'ping'},EmptyResultSchema,{timeout:4000})
bridge.connect(new PostMessageTransport(view.contentWindow,view.contentWindow))
  .then(()=>{view.src='https://marketing.test/index.html'})
`
const viewSource = `
import { connectHost } from '../src/doubao.js'
connectHost(ctx => { window.theme = ctx.theme }).then(api => { window.marketingHost = api })
`
async function compile(source) {
  const res = await build({
    stdin:{contents:source,resolveDir:dir}, format:'iife', platform:'browser',
    bundle:true, write:false, minify:true, logLevel:'silent'
  })
  return res.outputFiles[0].contents
}
const [host, view] = await Promise.all([compile(hostSource),compile(viewSource)])
const executable = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const browser = await chromium.launch({headless:true, ...(fs.existsSync(executable) ? {executablePath:executable} : {})})
const page = await browser.newPage({viewport:{width:1400,height:930}})
const errors = []
page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
page.on('console',m=>{if (m.type()==='error' && m.text().includes('Content Security Policy')) errors.push(m.text())})
const types = {'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript','.png':'image/png','.jpg':'image/jpeg','.webp':'image/webp','.mp4':'video/mp4','.svg':'image/svg+xml'}
await page.route('**/*',async route=>{
  const u=new URL(route.request().url())
  const reply=(contentType,body,headers={})=>route.fulfill({status:200,contentType,body,headers})
  if(u.origin===hostOrigin){
    if(u.pathname==='/host.js')return reply('text/javascript',Buffer.from(host))
    return reply('text/html','<!doctype html><style>body{margin:0}iframe{display:block;border:none;width:100%;height:100vh}</style><iframe sandbox="allow-scripts allow-forms" allow="clipboard-write"></iframe><script src="/host.js"></script>')
  }
  if(u.origin!==appOrigin) return route.abort('blockedbyclient')
  const headers={'Access-Control-Allow-Origin':'*','Content-Security-Policy':[
    "default-src 'none'", "form-action 'none'", "base-uri 'none'",
    'connect-src https://api.dailymotion.com https://public.api.bsky.app',
    "style-src 'unsafe-inline' "+appOrigin,"script-src 'unsafe-inline' "+appOrigin,
    'img-src blob: data: '+appOrigin,'media-src blob: data: '+appOrigin,
    'font-src data: '+appOrigin
  ].join('; ')}
  if(!testApp || u.pathname.startsWith('/unit.')){
    if(u.pathname.endsWith('.js'))return reply('text/javascript',Buffer.from(view),headers)
    return reply('text/html','<!doctype html><script src="./unit.js"></script>',headers)
  }
  const f=resolve(web,decodeURIComponent(u.pathname).slice(1))
  if(!f.startsWith(web+sep) || !fs.existsSync(f))return route.abort('failed')
  return reply(types[extname(f)]||'application/octet-stream',fs.readFileSync(f),headers)
})
async function start(search='') {
  await page.goto(hostOrigin+'/'+search)
  await page.waitForFunction(()=>window.ready,null,{timeout:12000})
  await page.evaluate(()=>window.ping())
  return page.frames().find(f=>f.url().startsWith(appOrigin))
}
try {
  const frame=await start()
  if(testApp){
    await frame.locator('body').getByText(/工作台|素材|热点|获客|VELA/).first().waitFor({timeout:10000})
    await frame.evaluate(async()=>Promise.all([...document.images].map(im=>im.decode())))
    for(const width of [1400,930,620]){
      await page.setViewportSize({width,height:930})
      await frame.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
      const overflow=await frame.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
      assert.ok(overflow<=1,'首页出现横向滚动 '+width+'px')
      if(process.env.MERCHANT_CAPTURE)await page.screenshot({path:join(process.env.MERCHANT_CAPTURE,'workbench-'+width+'.png')})
    }
    await page.setViewportSize({width:920,height:752})
    const card=await frame.locator('.inspire .scene').first().boundingBox()
    const art=await frame.locator('.inspire .sceneOpen img').first().boundingBox()
    assert.ok(art&&art.height>=card.height-1&&card.y+card.height<=580,'short video cards must clear composer')
    if(process.env.MERCHANT_CAPTURE)await page.screenshot({path:join(process.env.MERCHANT_CAPTURE,'workbench-first.png'),clip:{x:0,y:0,width:920,height:580}})
    const clearOfInput=async name=>{
      const b=await frame.getByRole('button',{name,exact:true}).boundingBox()
      assert.ok(b&&b.y>=0&&b.y+b.height<=580, name+' is under the native input bar '+JSON.stringify(b))
    }
    await clearOfInput('自动剪片')
    assert.equal(await frame.locator('video').count(),0)
    assert.equal(await frame.locator('.ws-gif img').evaluate(im=>im.src.startsWith('data:image/gif;')&&im.naturalWidth>0),true)
    await frame.getByRole('button',{name:'用我的商品'}).click()
    await clearOfInput('开始写广告')
    await frame.getByRole('button',{name:'取消',exact:true}).click()
    await frame.locator('button.sceneOpen').first().click({timeout:4500})
    const storyboard = await frame.getByLabel('可编辑分镜').inputValue()
    assert.match(storyboard,/VELA/)
    const button = name => frame.getByRole('button',{name,exact:true}).click({timeout:4500})
    await clearOfInput('交给豆包制作')
    await button('下载')
    await page.waitForFunction(()=>window.events.some(e=>e[0]==='save'),null,{timeout:5000})
    const file=await page.evaluate(()=>window.events.find(e=>e[0]==='save')[1])
    assert.equal(Buffer.from(file.blob,'base64').toString(),storyboard)
    await button('交给豆包制作')
    await clearOfInput('发送给豆包')
    assert.equal(await page.evaluate(()=>window.events.filter(e=>e[0]==='message').length),0)
    await button('发送给豆包')
    await page.waitForFunction(()=>window.events.some(e=>e[0]==='message'),null,{timeout:5000})
    const payload=await page.evaluate(()=>window.events.find(e=>e[0]==='message')[1])
    assert.match(payload.content[0].text,/VE-01/)
    assert.equal(payload.content[1].type,'image')
    await button('返回首页')
    await button('全部工具')
    await button('社媒运营')
    await button('X')
    await button('采购核验')
    await frame.getByText(/停止采购/).first().waitFor({timeout:4500})
    await button('导出 CSV')
    await page.waitForFunction(()=>window.events.filter(e=>e[0]==='save').length===2,null,{timeout:5000})
    await button('返回首页')
    await button('试写广告')
    await button('顾虑')
    await clearOfInput('让豆包精修')
    await frame.getByLabel('营销文案',{exact:true}).fill('Check the dimensions before you buy.')
    await button('返回首页')
    await button('全部工具')
    await button('7 天营销计划')
    await frame.getByRole('checkbox',{name:/完成写三版广告/}).click()
    await button('保留进度')
    await button('预览进度')
    assert.match(await frame.getByLabel('项目摘要').inputValue(),/Check the dimensions before you buy/)
    await button('关闭')
    await button('我的项目')
    await frame.locator('.oldBackup summary').click()
    await button('导出项目')
    await page.waitForFunction(()=>window.events.filter(e=>e[0]==='save').length===3,null,{timeout:8000})
    const project=await page.evaluate(()=>window.events.filter(e=>e[0]==='save').at(-1)[1])
    assert.equal(project.mimeType,'application/json')
    const buffer=Buffer.from(project.blob,'base64')
    const backup=JSON.parse(buffer.toString())
    assert.deepEqual(backup.data['plan-vela-US'].launch,[0])
    assert.equal(backup.data['write-ads-vela-US'].versions['顾虑'],'Check the dimensions before you buy.')
    await frame.locator('input[accept=".json"]').setInputFiles({name:'demo.json',mimeType:'application/json',buffer})
    await button('确认导入')
    await button('试写广告')
    assert.equal(await frame.getByLabel('营销文案',{exact:true}).inputValue(),'Check the dimensions before you buy.')
    await button('返回首页')
    await frame.getByLabel('商品名或链接').fill('NOVA Beverage Can')
    await frame.locator('.sceneOpen').filter({hasText:'火箭回收'}).click()
    await button('生成同款 · 6 秒')
    await frame.locator('video[controls]').waitFor({timeout:90000})
    const clip=frame.getByLabel('成片预览')
    await clip.evaluate(v=>v.play())
    await frame.waitForFunction(()=>document.querySelector('video[controls]').currentTime>.15)
    assert.deepEqual(await clip.evaluate(v=>[v.videoWidth,v.videoHeight]),[720,1280])
    await button('保存 MP4')
    await page.waitForFunction(()=>window.events.filter(e=>e[0]==='save').length===4,null,{timeout:12000})
    const movie=await page.evaluate(()=>window.events.filter(e=>e[0]==='save').at(-1)[1])
    assert.equal(movie.mimeType,'video/mp4')
    const mp4=Buffer.from(movie.blob,'base64')
    assert.equal(mp4.toString('ascii',4,8),'ftyp')
    assert.ok(mp4.includes(Buffer.from('mp4a'))&&mp4.includes(Buffer.from('avc1')))
    await button('安排发布')
    await frame.getByLabel('运营平台').waitFor()
    console.log('PASS  packaged homepage / MCP handshake / images / widths / storyboard / confirmed task / CSV / ad copy / host project save & restore / real 3D shot, playback, MP4 export and scheduling')
  } else {
    await frame.waitForFunction(()=>window.marketingHost)
    assert.equal(await frame.evaluate(()=>window.theme),'light')
    await page.evaluate(()=>window.bridge.setHostContext({theme:'dark'}))
    await frame.waitForFunction(()=>window.theme==='dark')
    const status=await frame.evaluate(async()=>{
      await window.marketingHost.open('https://example.org/testing')
      await window.marketingHost.save('工作台.json','application/json','e30=')
      return (await window.marketingHost.send('生成 VE-01 商品卡','data:image/png;base64,iVBORw0KGgo=')).status
    })
    assert.equal(status,'submitted')
    const events=await page.evaluate(()=>window.events)
    assert.equal(events.length,3)
    assert.equal(events[0][1],'https://example.org/testing')
    assert.equal(decodeURIComponent(events[1][1].uri),'file:///工作台.json')
    assert.equal(events[1][1].blob,'e30=')
    assert.equal(events[2][1].role,'user')
    assert.equal(events[2][1].content[1].mimeType,'image/png')
    await assert.rejects(frame.evaluate(()=>window.marketingHost.send('重复')),/两秒/)
    await assert.rejects(frame.evaluate(()=>window.marketingHost.open('http:\/\/example.org')),/HTTPS/)
    await assert.rejects(frame.evaluate(()=>window.marketingHost.save('../private','text/plain','YQ==')),/文件名/)
    await assert.rejects(frame.evaluate(()=>window.marketingHost.send('test','data:image/png;base64,'+'A'.repeat(4*1024*1024+4))),/3 MB/)
    const plain=await start('?text')
    await plain.waitForFunction(()=>window.marketingHost)
    await assert.rejects(plain.evaluate(()=>window.marketingHost.send('title','data:image/png;base64,YQ==')),/取消附图/)
    await page.evaluate(()=>window.nextStatus='drafted')
    await assert.rejects(plain.evaluate(()=>window.marketingHost.send('title')),/草稿/)
    console.log('PASS  MCP handshake / ping / theme / HTTPS / download / text + image / capability, size and rate limits / draft status')
  }
  assert.deepEqual(errors,[])
} finally {
  await browser.close()
}
