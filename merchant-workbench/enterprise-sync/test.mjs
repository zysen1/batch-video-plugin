import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, statSync, symlinkSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { start } from './server.mjs'
import { openDatabase, provision } from './store.mjs'
import { openCompanyStore } from '../src/companyStore.js'

function data(note = '样品') {
  return {
    project: {
      version: 1,
      products: [{ id: 'paper', name: '纸盒', images: [] }],
      active: 'paper',
      market: 'US',
      drafts: [],
      favs: [],
      data: { note },
    },
    resume: { scene: 'drift', channel: 'tiktok', page: 'creative' },
  }
}
function checkError(res, code) {
  assert.equal(res.isError, true)
  assert.deepEqual(res.structuredContent, { code })
  assert.ok(!JSON.stringify(res).includes('样品'))
}

test('MCP 客户端全流程、重启恢复、隔离、并发版本冲突、撤销、容量与损坏保护', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'project-sync-'))
  const clients = []
  const servers = new Set()
  const admin = openDatabase(dir, true)
  t.after(async () => {
    for (const c of clients) await c.close()
    for (const s of servers) await s.close()
    admin.close()
    rmSync(dir, { recursive: true, force: true })
  })
  function issue(label, action = 'add') {
    const file = join(dir, label + '-' + action)
    provision(admin, action, label, file)
    assert.equal(statSync(file).mode & 0o777, 0o600)
    return readFileSync(file, 'utf8').trim()
  }
  const a = issue('a'),
    b = issue('b')
  assert.ok(a !== b)
  assert.equal(statSync(join(dir, 'projects.sqlite')).mode & 0o777, 0o600)
  assert.ok(!readFileSync(join(dir, 'projects.sqlite')).includes(a))
  assert.throws(() => provision(admin, 'rotate', 'a', join(dir, 'a-add')))
  assert.throws(() => provision(admin, 'add', 'a', join(dir, 'unused')))
  assert.ok(!existsSync(join(dir, 'unused')))

  const sample = data()
  const limit = Buffer.byteLength(JSON.stringify(sample))
  async function run() {
    const s = await start({ dir, limit })
    servers.add(s)
    return s
  }
  const url = (s) => new URL('http://127.0.0.1:' + s.port + '/mcp')
  async function link(server, token) {
    const client = new Client({ name: 'workbench-test', version: '1.0.0' })
    clients.push(client)
    await client.connect(
      new StreamableHTTPClientTransport(url(server), {
        requestInit: { headers: { authorization: 'Bearer ' + token } },
      }),
    )
    return {
      tools: async () => (await client.listTools()).tools,
      read: (params = {}) => client.callTool({ name: 'project_read', arguments: params }),
      save: (value, expectedRev, extra) =>
        client.callTool({ name: 'project_write', arguments: { value, expectedRev, ...extra } }),
    }
  }
  const first = await run()
  const raw = (header = {}, body = '{}') =>
    fetch(url(first), {
      method: 'POST',
      headers: { 'content-type': 'application/json', ...header },
      body,
    })
  assert.equal((await raw()).status, 401)
  assert.equal((await raw({ authorization: 'Bearer ' + 'a'.repeat(43) })).status, 401)
  assert.equal((await raw({ authorization: 'Bearer ' + a, origin: 'null' })).status, 403)
  assert.equal((await raw({ authorization: 'Bearer ' + a }, '{"broken":')).status, 400)
  const alice = await link(first, a),
    bob = await link(first, b)
  assert.deepEqual(
    (await alice.tools()).map((t) => t.name),
    ['project_read', 'project_write'],
  )
  const empty = { rev: 0, at: 0, value: null }
  assert.deepEqual((await alice.read()).structuredContent, empty)
  checkError(await bob.read({ label: 'a' }), 'INVALID')
  checkError(await bob.save(sample, 0, { account: 'a' }), 'INVALID')
  checkError(await alice.save(sample, -1), 'INVALID')
  checkError(await alice.save(sample, 0.3), 'INVALID')
  checkError(await alice.save({ project: {}, resume: {} }, 0), 'INVALID')
  checkError(await alice.save({ ...sample, resume: null }, 0), 'INVALID')
  const saved = await alice.save(sample, 0)
  assert.equal(saved.structuredContent.rev, 1)
  assert.ok(saved.structuredContent.at > 0)
  assert.ok(!JSON.stringify(saved).includes('样品'))
  assert.deepEqual((await bob.read()).structuredContent, empty)
  checkError(await alice.save(data('样品1'), 1), 'QUOTA')
  assert.deepEqual((await alice.read()).structuredContent, {
    ...saved.structuredContent,
    value: sample,
  })
  const bobData = data('乙')
  assert.equal((await bob.save(bobData, 0)).structuredContent.rev, 1)
  await first.close()
  servers.delete(first)
  const second = await run(),
    concurrent = await run()
  const v1 = await link(second, a),
    v2 = await link(concurrent, a)
  assert.deepEqual((await v1.read()).structuredContent.value, sample)
  const candidates = [data('甲1'), data('甲2')]
  const both = await Promise.all([v1.save(candidates[0], 1), v2.save(candidates[1], 1)])
  const winner = both.findIndex((r) => r.structuredContent.rev === 2)
  assert.ok(winner !== -1)
  checkError(both[1 - winner], 'CONFLICT')
  assert.deepEqual((await v2.read()).structuredContent.value, candidates[winner])
  const rotated = issue('a', 'rotate')
  assert.equal(
    (await fetch(url(second), { method: 'POST', headers: { authorization: 'Bearer ' + a } }))
      .status,
    401,
  )
  const v3 = await link(second, rotated)
  assert.deepEqual((await v3.read()).structuredContent.value, candidates[winner])
  admin.prepare("UPDATE accounts SET payload=? WHERE label='a'").run('{"unreadable":')
  checkError(await v3.read(), 'CORRUPT')
  checkError(await v3.save(sample, 2), 'CORRUPT')
  assert.equal(
    admin.prepare("SELECT payload FROM accounts WHERE label='a'").get().payload,
    '{"unreadable":',
  )
  const bob2 = await link(second, b)
  assert.deepEqual((await bob2.read()).structuredContent.value, bobData)
  provision(admin, 'revoke', 'b')
  assert.equal(
    (await fetch(url(second), { method: 'POST', headers: { authorization: 'Bearer ' + b } }))
      .status,
    401,
  )
})

test('拒绝把账户库写到符号链接', (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'project-links-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  symlinkSync(join(dir, 'absent'), join(dir, 'projects.sqlite'))
  assert.throws(() => openDatabase(dir, true))
  assert.ok(!existsSync(join(dir, 'absent')))
})

test('工作台适配器保存纸盒样例，重启后通过全新 MCP 连接恢复图片、文案和工作位置', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'merchant-adapter-'))
  const file = join(dir, 'user.key')
  const db = openDatabase(dir, true)
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  try {
    provision(db, 'add', 'adapter-test', file)
  } finally {
    db.close()
  }
  const token = readFileSync(file, 'utf8').trim()
  const value = {
    project: JSON.parse(
      readFileSync(new URL('../docs/礼品纸盒示例项目.json', import.meta.url), 'utf8'),
    ),
    resume: { page: 'creative', scene: 'drift', channel: 'tiktok' },
  }
  async function session(action) {
    const svc = await start({ dir })
    const client = new Client({ name: 'workbench-adapter', version: '1.0.0' })
    const store = openCompanyStore({
      callProject: (name, args) => client.callTool({ name, arguments: args }),
    })
    try {
      await client.connect(
        new StreamableHTTPClientTransport(new URL('http://127.0.0.1:' + svc.port + '/mcp'), {
          requestInit: { headers: { Authorization: 'Bearer ' + token } },
        }),
      )
      return await action(store)
    } finally {
      store.close()
      await client.close()
      await svc.close()
    }
  }
  const meta = await session(async (store) => {
    assert.equal(await store.read(), null)
    return store.write(value, 0)
  })
  const saved = await session((store) => store.read())
  assert.equal(meta.rev, 1)
  assert.equal(saved.rev, meta.rev)
  assert.equal(saved.at, meta.at)
  assert.ok(JSON.stringify(saved.value) === JSON.stringify(value), '恢复后的项目内容已改变')
})

test('运营周报默认不可用，开启后仅汇总已授权账户当前商品的手填数据', async (t) => {
  const { marketDay, shiftDay } = await import('../src/operations.js')
  const dir = mkdtempSync(join(tmpdir(), 'merchant-operations-'))
  const admin = openDatabase(dir, true)
  const services = [],
    clients = []
  t.after(async () => {
    for (const client of clients) await client.close()
    for (const service of services) await service.close()
    admin.close()
    rmSync(dir, { recursive: true, force: true })
  })
  function tokenFor(label) {
    const path = join(dir, label + '.key')
    provision(admin, 'add', label, path)
    return readFileSync(path, 'utf8').trim()
  }
  const tokenA = tokenFor('a'),
    tokenB = tokenFor('b')
  async function attach(server, token) {
    const client = new Client({ name: 'weekly-report-test', version: '1.0.0' })
    clients.push(client)
    await client.connect(
      new StreamableHTTPClientTransport(new URL('http://127.0.0.1:' + server.port + '/mcp'), {
        requestInit: { headers: { Authorization: 'Bearer ' + token } },
      }),
    )
    return {
      names: async () => (await client.listTools()).tools.map((t) => t.name),
      report: (params = {}) => client.callTool({ name: 'operations_week', arguments: params }),
      save: (value) =>
        client.callTool({ name: 'project_write', arguments: { value, expectedRev: 0 } }),
      read: async () =>
        (await client.callTool({ name: 'project_read', arguments: {} })).structuredContent,
    }
  }
  const storage = await start({ dir })
  services.push(storage)
  const disabled = await attach(storage, tokenA)
  assert.deepEqual(await disabled.names(), ['project_read', 'project_write'])
  checkError(await disabled.report(), 'INVALID')

  const server = await start({ dir, enableOperations: true })
  services.push(server)
  const alice = await attach(server, tokenA)
  const bob = await attach(server, tokenB)
  assert.deepEqual(await alice.names(), ['project_read', 'project_write', 'operations_week'])
  assert.deepEqual((await alice.report()).structuredContent, { rev: 0, days: [] })
  const today = marketDay('US')
  const value = data('私密备注')
  const entries = {
    [today]: {
      channel: 'tiktok',
      tiktok: {
        done: true,
        time: '14:45',
        metrics: ['1000', '20', '0'],
        copy: '未发布草稿',
        link: 'https://example.org/private',
      },
    },
    [shiftDay(today, 1)]: {
      channel: 'amazon',
      amazon: { time: '无效时间', metrics: ['100', '商家备注'] },
    },
  }
  value.project.data['operations-paper-US'] = { start: today, entries }
  value.project.data['operations-paper-DE'] = {
    entries: { [today]: { channel: 'amazon', amazon: { metrics: ['9888', '5'] } } },
  }
  value.project.products[0].images = ['私有图片']
  value.project.products.push({ id: 'other', name: '另一个商品', images: [] })
  value.project.data['operations-other-US'] = {
    entries: { [today]: { channel: 'amazon', amazon: { metrics: ['9888', '5'] } } },
  }
  assert.equal((await alice.save(value)).structuredContent.rev, 1)
  const before = await alice.read()
  const result = await alice.report()
  assert.equal(result.isError, false)
  const report = result.structuredContent
  assert.equal(report.rev, 1)
  assert.equal(report.days.length, 7)
  assert.equal(report.done, 1)
  assert.equal(report.measured, 2)
  assert.equal(report.start, today)
  assert.equal(report.days[0].summary, '点击率 2% · 点击下单率 0%')
  assert.equal(report.days[0].time, '14:45')
  assert.equal(report.days[1].metrics[1].value, null)
  assert.equal(report.days[1].needsReview, true)
  assert.equal(report.days[1].time, null)
  assert.doesNotMatch(
    JSON.stringify(result),
    /私密备注|商家备注|私有图片|未发布草稿|example.org|另一个商品|无效时间|9888/,
  )
  assert.deepEqual((await bob.report()).structuredContent, { rev: 0, days: [] })
  checkError(await bob.report({ account: 'a' }), 'INVALID')
  checkError(await alice.report({ week: 'invalid' }), 'INVALID')
  checkError(await alice.report({ week: ['current'] }), 'INVALID')
  checkError(await alice.report({ product: 'other' }), 'INVALID')
  checkError(await alice.report({ market: 'DE' }), 'INVALID')
  assert.equal((await alice.report({ week: 'next' })).structuredContent.start, shiftDay(today, 7))
  assert.equal((await alice.report({ week: 'previous' })).structuredContent.measured, 0)
  assert.deepEqual(await alice.read(), before)
  assert.deepEqual(await disabled.read(), before)
  provision(admin, 'revoke', 'a')
  await assert.rejects(alice.report(), { code: 401 })
  assert.deepEqual((await bob.report()).structuredContent, { rev: 0, days: [] })
})
