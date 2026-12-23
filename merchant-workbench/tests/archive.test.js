import assert from 'node:assert/strict'
import test from 'node:test'
import { fitProject } from '../src/archive.js'
import { initial, demo, validateProject } from '../src/domain.js'

const image = (n, type = 'png') => 'data:image/' + type + ';base64,' + 'AAAA'.repeat(n)
const project = (a, b = []) => ({
  ...initial,
  products: [
    { ...demo, images: a },
    { ...demo, id: 'other', sku: 'VE-02', images: b },
  ],
  data: { report: { orders: 8, notes: '销售额 🗾' } },
  drafts: [{ sku: demo.id, market: 'US', id: 'd', text: '中文文案', title: '杯子', source: '站点' }],
})
const size = (value) => Buffer.byteLength(JSON.stringify(value))
const verify = (result, mode, expected) => {
  assert.equal(result.mode, mode)
  assert.equal(result.bytes, size(expected))
  assert.equal(result.json, JSON.stringify(expected))
  assert.deepEqual(validateProject(JSON.parse(result.json)), expected)
}

test('Exact UTF-8 boundary keeps the original JSON without image processing', async () => {
  const s = project([image(10), image(20)], [image(30)])
  let calls = 0
  verify(await fitProject(s, size(s), () => calls++), 'original', s)
  assert.equal(calls, 0)
})

test('Largest image is reduced first without changing original data or image order', async () => {
  const s = project([image(10), image(15)], [image(200)])
  const saved = structuredClone(s)
  const expected = project([image(10), image(15)], [image(20, 'webp')])
  const calls = []
  const result = await fitProject(s, size(expected), async (src) => {
    calls.push(src)
    return image(20, 'webp')
  })
  verify(result, 'compressed', expected)
  assert.deepEqual(calls, [image(200)])
  assert.deepEqual(s, saved)
})

test('Further passes use original sources and tolerate a failed decoder', async () => {
  const s = project([image(200), image(10)])
  const expected = project([image(8, 'webp'), image(10)])
  const sources = []
  const result = await fitProject(s, size(expected), (src, edge) => {
    if (src === image(10)) throw Error('unsupported')
    sources.push(src)
    return image(edge > 1000 ? 150 : 8, 'webp')
  })
  verify(result, 'compressed', expected)
  assert.deepEqual(sources, [image(200), image(200)])
})

test('Text fallback preserves product information, drafts, and reports even above the limit', async () => {
  const s = project([image(100)], [image(50)])
  const expected = project([])
  const failed = await fitProject(s, size(expected) + 1, async () => 'data:,')
  verify(failed, 'text', expected)
  verify(await fitProject(s, 1), 'text', expected)
  assert.deepEqual(s, project([image(100)], [image(50)]))
})
