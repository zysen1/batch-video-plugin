import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { chromium } from '@playwright/test'

const moduleURL =
  'data:text/javascript;base64,' +
  (await readFile(new URL('../src/autostore.js', import.meta.url))).toString('base64')
const current = 'marketing:2.1:current'
const payload = {
  project: { active: 'gift', products: [{ name: '礼盒', images: ['test-image'] }] },
  route: 'ads',
}
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const ctx = await browser.newContext({ serviceWorkers: 'block' })
await ctx.route('**/*', (route) =>
  route.fulfill({
    status: 200,
    contentType: 'text/html',
    body: '<!DOCTYPE html><title>Auto-save test</title>',
  }),
)
async function open(domain, noIDB = false) {
  const page = await ctx.newPage()
  await page.goto(
    domain === 'file' ? new URL('./autostore.mjs', import.meta.url).href : 'https://' + domain + '.invalid/',
  )
  const kind = await page.evaluate(
    async ({ moduleURL, noIDB }) => {
      if (noIDB)
        Object.defineProperty(window, 'indexedDB', {
          get() {
            throw new DOMException('Denied', 'SecurityError')
          },
        })
      const { openStore } = await import(moduleURL)
      window.store = await openStore()
      return window.store?.kind ?? null
    },
    { moduleURL, noIDB },
  )
  return { page, kind }
}

const read = (page) => page.evaluate(() => window.store.read())
const write = (page, rev, value) =>
  page.evaluate(
    async ({ rev, value }) => {
      try {
        return await window.store.write(value, rev)
      } catch (error) {
        return error.code
      }
    },
    { rev, value },
  )

try {
  for (const backend of ['indexeddb', 'local']) {
    const noIDB = backend === 'local'
    const first = await open(backend, noIDB)
    assert.equal(first.kind, backend)
    assert.equal(await read(first.page), null)
    await first.page.evaluate(() => {
      localStorage.setItem('selection:current', 'selection-data')
      localStorage.setItem('marketing:3:current', 'v3-data')
    })
    assert.equal(await write(first.page, 1, 'bad revision'), 'CONFLICT')
    const saved = await write(first.page, 0, payload)
    assert.equal(saved.rev, 1)
    assert.ok(saved.at > 0)
    await first.page.close()
    const a = await open(backend, noIDB)
    const b = await open(backend, noIDB)
    assert.deepEqual(await read(a.page), { ...saved, value: payload })
    const two = await Promise.all([write(a.page, 1, { route: 'home' }), write(b.page, 1, { route: 'week' })])
    assert.equal(two.filter((x) => x === 'CONFLICT').length, 1)
    const previous = await read(b.page)
    assert.equal(previous.rev, 2)
    assert.equal(previous.value.route, two[0] === 'CONFLICT' ? 'week' : 'home')
    assert.equal(await write(a.page, 1, {}), 'CONFLICT')
    assert.equal(await write(a.page, 2, undefined), 'CORRUPT')
    if (noIDB) {
      const result = await a.page.evaluate(async () => {
        try {
          return await window.store.write({ large: 'q'.repeat(8 * 1024 * 1024) }, 2)
        } catch (error) {
          return error.code
        }
      })
      assert.equal(result, 'QUOTA')
    } else {
      const result = await a.page.evaluate(async () => {
        const put = IDBObjectStore.prototype.put
        IDBObjectStore.prototype.put = () => {
          throw new DOMException('Quota', 'QuotaExceededError')
        }
        try {
          return await window.store.write({ large: 'simulated' }, 2)
        } catch (error) {
          return error.code
        } finally {
          IDBObjectStore.prototype.put = put
        }
      })
      assert.equal(result, 'QUOTA')
    }
    assert.deepEqual(await read(a.page), previous)
    assert.deepEqual(
      await a.page.evaluate(() => [
        localStorage.getItem('selection:current'),
        localStorage.getItem('marketing:3:current'),
      ]),
      ['selection-data', 'v3-data'],
    )
    await a.page.evaluate(() => window.store.close())
    assert.equal(await write(a.page, 2, {}), 'CLOSED')
    await a.page.close()
    await b.page.close()

    // Simulate a host regaining IndexedDB access after it had only local storage.
    const again = await open(backend)
    assert.equal(again.kind, backend)
    assert.deepEqual(await read(again.page), previous)
    await again.page.evaluate(
      async ({ current, noIDB }) => {
        if (noIDB) return localStorage.setItem(current, '{malformed key')
        await new Promise((resolve, reject) => {
          const req = indexedDB.open('marketing:2.1:projects')
          req.onerror = () => reject(req.error)
          req.onsuccess = () => {
            const db = req.result
            const tx = db.transaction('snapshots', 'readwrite')
            tx.objectStore('snapshots').put({ rev: 2, at: Date.now() }, current)
            tx.oncomplete = () => {
              db.close()
              resolve()
            }
            tx.onabort = () => reject(tx.error)
          }
        })
      },
      { current, noIDB },
    )
    const bad = await again.page.evaluate(async () => {
      try {
        return await window.store.read()
      } catch (error) {
        return error.code
      }
    })
    assert.equal(bad, 'CORRUPT')
    assert.equal(await write(again.page, 2, {}), 'CORRUPT')
    assert.equal(await write(again.page, 0, {}), 'CORRUPT')
    await again.page.close()
    console.log(
      'PASS',
      backend,
      'reopen, concurrent tabs, stale revision, quota rollback, corruption, namespace isolation',
    )
  }
  const file = await open('file')
  assert.equal(file.kind, 'indexeddb')
  assert.equal((await write(file.page, 0, payload)).rev, 1)
  await file.page.close()
  const reopenedFile = await open('file')
  assert.deepEqual((await read(reopenedFile.page)).value, payload)
  await reopenedFile.page.close()
  console.log('PASS standalone file origin can reopen the same snapshot')

  const outer = await open('sandbox')
  await outer.page.setContent('<iframe sandbox="allow-scripts" srcdoc="<p>Fully isolated</p>"></iframe>')
  const child = outer.page.frames().find((frame) => frame !== outer.page.mainFrame())
  const status = await child.evaluate(async (url) => {
    const { openStore } = await import(url)
    return { origin: self.origin, unavailable: (await openStore()) === null }
  }, moduleURL)
  assert.deepEqual(status, { origin: 'null', unavailable: true })
  console.log('PASS opaque sandbox cannot create storage')
} finally {
  await browser.close()
}
