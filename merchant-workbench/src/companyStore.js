import { validateProject } from './domain.js'

const maxBytes = 25 * 1024 * 1024
const codes = new Set(['CONFLICT', 'QUOTA', 'CORRUPT', 'INVALID'])

function failure(code) {
  return Object.assign(new Error('企业项目未完成同步。'), { code })
}

function receipt(data) {
  if (!Number.isSafeInteger(data?.rev) || data.rev < 1 || !Number.isSafeInteger(data.at) || data.at < 1)
    throw failure('CORRUPT')
  return { rev: data.rev, at: data.at }
}

function checkValue(value, code) {
  try {
    validateProject(value?.project)
    if (!value.resume || typeof value.resume !== 'object' || Array.isArray(value.resume)) throw failure(code)
    if (new TextEncoder().encode(JSON.stringify(value)).byteLength > maxBytes) throw failure('QUOTA')
  } catch (error) {
    throw failure(error?.code === 'QUOTA' ? 'QUOTA' : code)
  }
}

// The authenticated host connection owns the project identity. Neither IDs nor credentials
// from the document are sent to the server. An ambiguous write must be re-read before retry.
export function openCompanyStore(bridge) {
  if (typeof bridge?.callProject !== 'function') throw failure('UNAVAILABLE')
  let rev = null
  let closed = false
  let busy = false

  async function request(name, args) {
    if (closed) throw failure('CLOSED')
    if (busy) throw failure('CONFLICT')
    busy = true
    try {
      const result = await bridge.callProject(name, args)
      if (closed) throw failure('CLOSED')
      const data = result?.structuredContent
      if (result?.isError) throw failure(codes.has(data?.code) ? data.code : 'UNAVAILABLE')
      if (!data || typeof data !== 'object' || Array.isArray(data) || data.code != null)
        throw failure('CORRUPT')
      return data
    } catch (error) {
      // Do not guess whether a timeout occurred before or after a server commit.
      rev = null
      throw failure(closed ? 'CLOSED' : codes.has(error?.code) ? error.code : 'UNAVAILABLE')
    } finally {
      busy = false
    }
  }

  return {
    kind: 'company',
    async read() {
      if (busy) throw failure('CONFLICT')
      rev = null
      const data = await request('project_read', {})
      if (data.rev === 0 && data.at === 0 && data.value === null) {
        rev = 0
        return null
      }
      const meta = receipt(data)
      checkValue(data.value, 'CORRUPT')
      rev = meta.rev
      return { ...meta, value: data.value }
    },
    async write(value, expectedRev) {
      if (closed) throw failure('CLOSED')
      if (busy || rev === null || rev !== expectedRev) throw failure('CONFLICT')
      checkValue(value, 'INVALID')
      const data = await request('project_write', { value, expectedRev })
      rev = null
      const meta = receipt(data)
      if (meta.rev !== expectedRev + 1) throw failure('CORRUPT')
      rev = meta.rev
      return meta
    },
    close() {
      closed = true
      rev = null
    },
  }
}
