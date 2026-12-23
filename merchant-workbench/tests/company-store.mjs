import test from 'node:test'
import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { initial } from '../src/domain.js'
import { openCompanyStore } from '../src/companyStore.js'
import { prepareWorkspace } from '../src/useWorkspace.js'

const project = { ...initial, market: 'DE' }
const resume = { page: 'ads', channel: 'facebook', scene: 'drift' }
const value = { project, resume }
const empty = { rev: 0, at: 0, value: null }
const sample = { rev: 4, at: 1000, value }
const result = (structuredContent) => ({ content: [], structuredContent })

function mock(t, name, value) {
  const old = Object.getOwnPropertyDescriptor(globalThis, name)
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true })
  t.after(() => (old ? Object.defineProperty(globalThis, name, old) : delete globalThis[name]))
}
function enterprise(t) {
  mock(t, 'document', {
    querySelector: (selector) => (selector === 'meta[name="merchant-sync"][content="projects"]' ? {} : null),
  })
}
function forbidStorage(t) {
  let touched = false
  const fail = () => {
    touched = true
    throw Error('No browser storage in a host frame')
  }
  mock(t, 'indexedDB', { open: fail })
  mock(t, 'localStorage', { getItem: fail })
  mock(t, 'window', {
    get MERCHANT_SEED() {
      return fail()
    },
  })
  t.after(() => assert.equal(touched, false))
}

test('Personal frame skips the host promise, enterprise tools, browser storage and seeds', async (t) => {
  forbidStorage(t)
  mock(t, 'document', { querySelector: () => null })
  let touched = false
  const boot = await prepareWorkspace(true, {
    then() {
      touched = true
      throw Error('No bridge expected')
    },
  })
  assert.equal(touched, false)
  assert.equal(boot.company, false)
  assert.equal(boot.status, 'session')
  assert.equal(boot.store, null)
})

test('Two standalone HTML seeds are isolated from each other and the plain preview', async (t) => {
  enterprise(t)
  mock(t, 'window', {})
  mock(t, 'indexedDB', undefined)
  const files = new Map()
  mock(t, 'localStorage', {
    getItem: (k) => files.get(k) ?? null,
    setItem: (k, v) => files.set(k, v),
    removeItem: (k) => files.delete(k),
  })
  let sent = false
  const load = () =>
    prepareWorkspace(false, {
      then() {
        sent = true
        throw Error('Not embedded')
      },
    })
  const plain = await load()
  await plain.store.write({ project: initial, route: { ...resume, page: 'week' } }, 0)
  plain.store.close()
  const first = { id: randomUUID(), project, resume }
  const second = { ...first, id: randomUUID(), project: { ...initial, market: 'GB' } }
  window.MERCHANT_SEED = first
  const own = await load()
  assert.equal(own.status, 'ready')
  assert.deepEqual(own.resume, resume)
  assert.equal(own.project.market, 'DE')
  await own.store.write({ project: { ...project, market: 'JP' }, resume: { ...resume, page: 'creator' } }, 0)
  own.store.close()
  window.MERCHANT_SEED = second
  const other = await load()
  assert.equal(other.project.market, 'GB')
  assert.equal(other.status, 'ready')
  await other.store.write({ project: second.project, resume }, 0)
  other.store.close()
  window.MERCHANT_SEED = first
  const reopened = await load()
  assert.equal(reopened.project.market, 'JP')
  assert.equal(reopened.resume.page, 'creator')
  reopened.store.close()
  for (const invalid of [null, {}, { ...first, id: '../current' }, { ...first, project: {} }]) {
    window.MERCHANT_SEED = invalid
    const failed = await load()
    assert.equal(failed.status, 'error')
    assert.equal(failed.store, null)
  }
  delete window.MERCHANT_SEED
  const restored = await load()
  assert.equal(restored.project.market, 'US')
  assert.equal(restored.resume.page, 'week')
  assert.equal(files.size, 3)
  assert.equal(sent, false)
})

test('IndexedDB gets distinct database names and keys per seed, preserving preview compatibility', async (t) => {
  const dbNames = []
  mock(t, 'window', {})
  mock(t, 'localStorage', undefined)
  mock(t, 'indexedDB', {
    open(database) {
      dbNames.push(database)
      const req = {
        result: {
          objectStoreNames: { contains: () => true },
          close() {},
          transaction() {
            const cursor = { result: null }
            const tx = {
              objectStore() {
                return {
                  openCursor(key) {
                    assert.equal(key, database.replace(/projects$/, 'current'))
                    queueMicrotask(() => {
                      cursor.onsuccess()
                      tx.oncomplete()
                    })
                    return cursor
                  },
                }
              },
            }
            return tx
          },
        },
      }
      queueMicrotask(() => req.onsuccess())
      return req
    },
  })
  for (const id of [null, randomUUID(), randomUUID()]) {
    if (id) window.MERCHANT_SEED = { id, ...value }
    const boot = await prepareWorkspace(false)
    assert.equal(boot.store.kind, 'indexeddb')
    boot.store.close()
  }
  assert.equal(dbNames[0], 'marketing:2.1:projects')
  assert.equal(new Set(dbNames).size, 3)
})

test('Explicit enterprise frame uses only project_read and project_write, with expected revision', async (t) => {
  enterprise(t)
  forbidStorage(t)
  let latest = empty
  const calls = []
  const host = Promise.resolve({
    async callProject(name, args) {
      calls.push([name, args])
      if (name === 'project_read') return result(latest)
      const meta = { rev: latest.rev + 1, at: 14763 }
      latest = { ...meta, value: args.value }
      return result(meta)
    },
  })
  const boot = await prepareWorkspace(true, host)
  assert.equal(boot.company, true)
  assert.equal(boot.status, 'ready')
  assert.match(boot.detail, /企业项目/)
  assert.equal(boot.rev, 0)
  assert.deepEqual(await boot.store.write(value, 0), { rev: 1, at: 14763 })
  await assert.rejects(boot.store.write(value, 0), { code: 'CONFLICT' })
  assert.deepEqual(calls, [
    ['project_read', {}],
    ['project_write', { value, expectedRev: 0 }],
  ])
  boot.store.close()
  await assert.rejects(boot.store.write(value, 1), { code: 'CLOSED' })
  const restored = await prepareWorkspace(true, host)
  assert.equal(restored.status, 'saved')
  assert.equal(restored.rev, 1)
  assert.deepEqual(restored.resume, resume)
  assert.deepEqual(restored.project, project)
  assert.equal(restored.store.kind, 'company')
})

test('Unavailable, malformed or rejected reads are never treated as an empty project', async (t) => {
  enterprise(t)
  forbidStorage(t)
  for (const bridge of [
    null,
    {},
    {
      callProject() {
        throw Error('Offline')
      },
    },
    ...[
      {},
      result(null),
      result({}),
      result({ rev: 0, at: 1, value: null }),
      result({ ...sample, value: {} }),
      result({ ...sample, value: { project: {}, resume } }),
      { isError: true, structuredContent: { code: 'CORRUPT' } },
    ].map((r) => ({ callProject: () => r })),
  ]) {
    const bad = await prepareWorkspace(true, Promise.resolve(bridge))
    assert.equal(bad.status, 'error')
    assert.match(bad.detail, /企业项目/)
    assert.equal(bad.store, null)
    assert.equal(bad.company, true)
  }
  const offline = await prepareWorkspace(true, Promise.reject(Error('Unavailable')))
  assert.equal(offline.store, null)
  assert.equal(offline.status, 'error')
})

test('Server errors, lost receipts and unexpected revisions block automatic replacement', async () => {
  for (const [expected, reply] of [
    ...['CONFLICT', 'QUOTA', 'INVALID', 'CORRUPT'].map((code) => [
      code,
      () => ({ isError: true, structuredContent: { code } }),
    ]),
    ['CORRUPT', () => result({ rev: 5 })],
    ['CORRUPT', () => result({ rev: 4, at: 2000 })],
    [
      'UNAVAILABLE',
      () => {
        throw Error('Unknown commit state')
      },
    ],
  ]) {
    let writes = 0
    const store = openCompanyStore({
      callProject(name) {
        if (name === 'project_read') return result(sample)
        writes++
        return reply()
      },
    })
    await assert.rejects(store.write(value, 0), { code: 'CONFLICT' })
    await store.read()
    await assert.rejects(store.write(value, 4), { code: expected })
    await assert.rejects(store.write(value, 4), { code: 'CONFLICT' })
    assert.equal(writes, 1)
  }
})

test('25 MiB limit counts UTF-8 bytes, rejecting excess locally without sending the data', async () => {
  let writes = 0
  const store = openCompanyStore({
    callProject(name) {
      if (name === 'project_read') return result(empty)
      writes++
      return result({ rev: 1, at: 2000 })
    },
  })
  await store.read()
  await assert.rejects(store.write({ project: {}, resume }, 0), { code: 'INVALID' })
  const large = { project: { ...project, data: { memo: '礼盒' } }, resume }
  const spare = 25 * 1024 * 1024 - Buffer.byteLength(JSON.stringify(large))
  large.project.data.memo += 'a'.repeat(spare) + '盒'
  await assert.rejects(store.write(large, 0), { code: 'QUOTA' })
  assert.equal(writes, 0)
  large.project.data.memo = large.project.data.memo.slice(0, -1)
  await store.write(large, 0)
  assert.equal(writes, 1)
})
