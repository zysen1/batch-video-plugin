// Usage: node tests/review-preview.mjs path/to/打开审片.html [youtube|tiktok]
import assert from 'node:assert/strict'
import { readFile, writeFile, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'
import { join } from 'node:path'
import { chromium } from '@playwright/test'

const dir = await mkdtemp(join(tmpdir(),'review-'))
const file = join(dir,'alone.html')
const errors = []
const html = await readFile(process.argv[2], 'utf8')
await writeFile(file,html)
const browser=await chromium.launch({channel:'chrome',headless:true})
try {
  const page=await browser.newPage({viewport:{width:390,height:750},offline:true})
  page.on('pageerror',e=>errors.push(e.message))
  page.on('request',r=>{if (r.url()!==pathToFileURL(file).href && !r.url().startsWith('data:')) errors.push(r.url())})
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText: async s=>{window.copied=s}}}))
  await page.goto(pathToFileURL(file).href)
  assert.equal(await page.locator('[aria-selected="true"]').innerText(),process.argv[3]==='tiktok'?'TikTok':'YouTube Shorts')
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
  const seen=[]
  for (const [i,channel] of ['YouTube Shorts','TikTok'].entries()){
    await page.getByRole('button',{name:channel,exact:true}).click()
    await page.waitForFunction(()=>document.getElementById('screen').readyState>=1,null,{timeout:5000})
    const result=await page.locator('#screen').evaluate(async el=>{
      await el.play()
      await new Promise(r=>el.requestVideoFrameCallback(r))
      el.pause()
      return [el.currentSrc.startsWith('data:video/mp4;base64,'),el.videoWidth,el.videoHeight,el.duration]
    })
    seen.push(result)
    assert(result[0]&&result[1]>0&&result[2]>0&&result[3]>0)
    await page.locator('#copy').click()
    assert((await page.evaluate(()=>window.copied)).includes(await page.locator('#line0').innerText()))
    await page.locator('#hook').fill('Look at this detail.')
    await page.locator('#revise').click()
    const command=await page.evaluate(()=>window.copied)
    assert(command.includes('--channel '+(i?'tiktok':'youtube')+' --hook "Look at this detail."'))
    await page.locator('#date').fill('2027-01-08')
    await page.locator('#schedule').click()
    assert((await page.evaluate(()=>window.copied)).includes('--start-date 2027-01-08'))
  }
  assert.deepEqual(errors,[])
  console.log('PASS isolated preview · no sibling requests · both videos decoded · clipboard',seen)
} finally {
  await browser.close()
  await rm(dir,{recursive:true,force:true})
}
