import { createServer } from 'node:http'
import { Server } from '@modelcontextprotocol/sdk/server/index.js'
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js'
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js'
import { openDatabase, projects, MAX_BYTES } from './store.mjs'

const BODY_LIMIT = MAX_BYTES + 1024 * 1024
const fields = (properties) => ({
  type: 'object',
  properties,
  required: Object.keys(properties),
  additionalProperties: false,
})
const tools = [
  {
    name: 'project_read',
    description:
      '读取当前凭据所属账户的跨境营销工作台项目、恢复位置和版本。首次无存档时 value 为 null。',
    inputSchema: fields({}),
    annotations: { readOnlyHint: true, openWorldHint: false },
    _meta: { ui: { visibility: ['app'] } },
  },
  {
    name: 'project_write',
    description:
      '仅供工作台保存当前账户项目。提交完整项目和恢复位置，expectedRev 必须与上次读取的版本一致。冲突时保留原件。',
    inputSchema: fields({
      expectedRev: { type: 'integer', minimum: 0, maximum: Number.MAX_SAFE_INTEGER - 1 },
      value: fields({ project: { type: 'object' }, resume: { type: 'object' } }),
    }),
    annotations: {
      readOnlyHint: false,
      destructiveHint: true,
      openWorldHint: false,
      idempotentHint: false,
    },
    _meta: { ui: { visibility: ['app'] } },
  },
]
const failures = {
  QUOTA: '项目超过容量限制，请先保留本机副本。',
  CORRUPT: '无法验证或保存存档，请联系管理员核查。',
  CONFLICT: '另一窗口已保存新版本，请保留本机修改后重新读取。',
  INVALID: '项目参数无效或凭据已失效。',
}
function result(data, read) {
  const isError = !!data.code
  const text = isError
    ? failures[data.code]
    : read
      ? data.rev
        ? '已读取当前账户项目。'
        : '当前账户尚无项目。'
      : '已保存当前账户项目。'
  return {
    resultType: 'complete',
    isError,
    structuredContent: data,
    content: [{ type: 'text', text }],
  }
}

async function mcp(req, res, body, store, key, operations) {
  // A fresh SDK instance for each stateless HTTP request. No caller-selected session IDs.
  const server = new Server(
    { name: 'merchant-projects', version: '1.0.0' },
    { capabilities: { tools: {} } },
  )
  server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: operations ? [...tools, operations.tool] : tools,
  }))
  server.setRequestHandler(CallToolRequestSchema, async ({ params }) => {
    const args = params.arguments ?? {}
    if (operations && params.name === operations.tool.name) {
      const report = operations.report(args, () => store.run(key, 'project_read', {}))
      return report.code ? result(report, true) : report
    }
    return result(store.run(key, params.name, args), params.name === 'project_read')
  })
  const transport = new StreamableHTTPServerTransport({
    sessionIdGenerator: undefined,
    enableJsonResponse: true,
  })
  res.once('close', () => {
    void server.close().catch(() => {})
  })
  await server.connect(transport)
  await transport.handleRequest(req, res, body)
}

function reject(res, status) {
  if (res.headersSent) return res.destroy()
  if (status === 405) res.setHeader('Allow', 'POST')
  if (status === 401) res.setHeader('WWW-Authenticate', 'Bearer realm="projects"')
  res.writeHead(status, { Connection: 'close' })
  res.end()
}

async function serve(req, res, store, operations) {
  res.setHeader('Cache-Control', 'no-store')
  if (req.url !== '/mcp') return reject(res, 404)
  if (req.method !== 'POST') return reject(res, 405)
  // This endpoint is for the host's remote MCP connector. No browser/CORS access.
  if (req.headers.origin !== undefined) return reject(res, 403)
  if (req.headersDistinct.authorization?.length !== 1) return reject(res, 401)
  const key = store.authorize(req.headers.authorization)
  if (!key) return reject(res, 401)
  if (
    req.headers['content-encoding'] ||
    !/^application\/json(?:\s*;|$)/i.test(req.headers['content-type'] ?? '')
  )
    return reject(res, 415)
  if (Number(req.headers['content-length']) > BODY_LIMIT) return reject(res, 413)
  const chunks = []
  let bytes = 0
  for await (const part of req.iterator({ destroyOnReturn: false })) {
    bytes += part.length
    if (bytes > BODY_LIMIT) return reject(res, 413)
    chunks.push(part)
  }
  let body
  try {
    const raw = new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks))
    body = JSON.parse(raw, (k, v) => {
      if (
        ['__proto__', 'constructor', 'prototype'].includes(k) ||
        (typeof v === 'number' && !Number.isFinite(v))
      )
        throw Error('INVALID')
      return v
    })
  } catch {
    return reject(res, 400)
  }
  if (
    body?.jsonrpc !== '2.0' ||
    typeof body.method !== 'string' ||
    !(
      body.id === undefined ||
      Number.isSafeInteger(body.id) ||
      (typeof body.id === 'string' && body.id.length <= 256)
    )
  )
    return reject(res, 400)
  await mcp(req, res, body, store, key, operations)
}

export async function start({ dir, port = 0, limit = MAX_BYTES, enableOperations = false }) {
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw Error('INVALID_PORT')
  // Keep the storage-only service independent of the workbench's planning module.
  const operations = enableOperations === true ? await import('./operations.mjs') : null
  const db = openDatabase(dir)
  try {
    const store = projects(db, limit)
    const http = createServer({ headersTimeout: 10000, requestTimeout: 60000 }, (req, res) => {
      serve(req, res, store, operations).catch(() => reject(res, 500))
    })
    await new Promise((resolve, reject) => {
      http.once('error', reject)
      http.listen(port, '127.0.0.1', resolve)
    })
    return {
      port: http.address().port,
      close: () =>
        new Promise((resolve) =>
          http.close(() => {
            db.close()
            resolve()
          }),
        ),
    }
  } catch (error) {
    db.close()
    throw error
  }
}

if (import.meta.main) {
  process.umask(0o077)
  try {
    const service = await start({
      dir: process.env.PROJECT_DATA_DIR,
      port: Number(process.env.PROJECT_PORT ?? 4291),
      limit: Number(process.env.PROJECT_MAX_BYTES ?? MAX_BYTES),
      enableOperations: process.env.PROJECT_OPERATIONS === '1',
    })
    let stopping = false
    for (const signal of ['SIGINT', 'SIGTERM'])
      process.once(signal, () => {
        if (!stopping) {
          stopping = true
          void service.close()
        }
      })
  } catch {
    process.stderr.write('无法启动，请核查数据目录、凭据库和回环端口配置。\n')
    process.exitCode = 1
  }
}
