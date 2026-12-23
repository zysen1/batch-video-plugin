import { createHash, randomBytes } from 'node:crypto'
import { lstatSync, mkdirSync, openSync, closeSync, writeFileSync, fsyncSync } from 'node:fs'
import { dirname, isAbsolute, join } from 'node:path'
import { DatabaseSync } from 'node:sqlite'

export const MAX_BYTES = 25 * 1024 * 1024
const sha = (value) => createHash('sha256').update(value).digest('hex')
const object = (val) => val !== null && typeof val === 'object' && !Array.isArray(val)
const fields = (v, keys) =>
  object(v) && Object.keys(v).length === keys.length && keys.every((k) => Object.hasOwn(v, k))

function valid(v) {
  if (!fields(v, ['project', 'resume']) || !object(v.project) || !object(v.resume)) return false
  const { version, products, active, market, drafts, favs, data } = v.project
  if (
    version !== 1 ||
    !Array.isArray(products) ||
    !products.length ||
    products.length > 60 ||
    !Array.isArray(drafts) ||
    !Array.isArray(favs) ||
    !object(data) ||
    !['US', 'GB', 'DE', 'JP'].includes(market)
  )
    return false
  const ids = new Set()
  for (const item of products) {
    if (
      !object(item) ||
      typeof item.id !== 'string' ||
      !/^[a-z0-9-]{1,50}$/.test(item.id) ||
      ids.has(item.id) ||
      typeof item.name !== 'string' ||
      !item.name.trim() ||
      !Array.isArray(item.images) ||
      !item.images.every((image) => typeof image === 'string')
    )
      return false
    ids.add(item.id)
  }
  return ids.has(active)
}

function secure(path, directory) {
  const st = lstatSync(path)
  if (
    (directory ? !st.isDirectory() : !st.isFile() || st.nlink !== 1) ||
    st.uid !== process.getuid() ||
    st.mode & 0o077
  )
    throw Error('PRIVATE_PATH_REQUIRED')
}

export function openDatabase(dir, init = false) {
  if (!isAbsolute(dir)) throw Error('ABSOLUTE_PATH_REQUIRED')
  if (init) mkdirSync(dir, { recursive: true, mode: 0o700 })
  secure(dir, true)
  const file = join(dir, 'projects.sqlite')
  if (init) {
    try {
      closeSync(openSync(file, 'wx', 0o600))
    } catch (error) {
      if (error.code !== 'EEXIST') throw error
    }
  }
  secure(file, false)
  const db = new DatabaseSync(file, { timeout: 3000, allowExtension: false })
  db.exec('PRAGMA trusted_schema=OFF; PRAGMA synchronous=FULL; PRAGMA temp_store=MEMORY;')
  if (init)
    db.exec(`CREATE TABLE IF NOT EXISTS accounts(
    label TEXT PRIMARY KEY NOT NULL, digest TEXT UNIQUE,
    rev INTEGER NOT NULL DEFAULT 0, at INTEGER NOT NULL DEFAULT 0,
    payload TEXT, checksum TEXT
  ) STRICT`)
  return db
}

// Only the operator can provision or revoke credentials. No HTTP admin routes.
export function provision(db, action, label, output) {
  if (
    !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(label ?? '') ||
    !['add', 'rotate', 'revoke'].includes(action)
  )
    throw Error('INVALID_ACCOUNT')
  if (action === 'revoke') {
    if (db.prepare('UPDATE accounts SET digest = NULL WHERE label=?').run(label).changes !== 1)
      throw Error('UNKNOWN_ACCOUNT')
    return
  }
  if (!isAbsolute(output)) throw Error('ABSOLUTE_PATH_REQUIRED')
  secure(dirname(output), true)
  const token = randomBytes(32).toString('base64url')
  db.exec('BEGIN IMMEDIATE')
  try {
    if (action === 'add')
      db.prepare('INSERT INTO accounts(label,digest) VALUES (?,?)').run(label, sha(token))
    else if (
      db.prepare('UPDATE accounts SET digest=? WHERE label=?').run(sha(token), label).changes !== 1
    )
      throw Error('UNKNOWN_ACCOUNT')
    const fd = openSync(output, 'wx', 0o600)
    try {
      writeFileSync(fd, token + '\n')
      fsyncSync(fd)
    } finally {
      closeSync(fd)
    }
    db.exec('COMMIT')
  } catch (error) {
    db.exec('ROLLBACK')
    throw error
  }
}

export function projects(db, limit = MAX_BYTES) {
  if (!Number.isSafeInteger(limit) || limit < 1 || limit > MAX_BYTES) throw Error('INVALID_LIMIT')
  const lookup = db.prepare('SELECT 1 FROM accounts WHERE digest=?')
  const fetch = db.prepare('SELECT rev,at,payload,checksum FROM accounts WHERE digest=?')
  const commit = db.prepare(
    'UPDATE accounts SET payload=?,checksum=?,rev=rev+1,at=? WHERE digest=? AND rev=?',
  )
  function read(key) {
    const row = fetch.get(key)
    if (!row) return { code: 'INVALID' }
    const { rev, at, payload, checksum } = row
    if (rev === 0 && at === 0 && payload === null && checksum === null)
      return { rev, at, value: null }
    if (
      !Number.isSafeInteger(rev) ||
      rev < 1 ||
      !Number.isSafeInteger(at) ||
      at < 1 ||
      typeof payload !== 'string' ||
      sha(payload) !== checksum
    )
      return { code: 'CORRUPT' }
    const value = JSON.parse(payload)
    return valid(value) ? { rev, at, value } : { code: 'CORRUPT' }
  }

  return {
    authorize(header) {
      const token = /^Bearer ([A-Za-z0-9_-]{43})$/i.exec(header ?? '')?.[1]
      if (!token) return null
      const key = sha(token)
      return lookup.get(key) ? key : null
    },
    run(key, name, args) {
      try {
        if (name === 'project_read' && fields(args, [])) return read(key)
        if (name !== 'project_write' || !fields(args, ['expectedRev', 'value']))
          return { code: 'INVALID' }
        const { value, expectedRev } = args
        if (
          !Number.isSafeInteger(expectedRev) ||
          expectedRev < 0 ||
          expectedRev >= Number.MAX_SAFE_INTEGER ||
          !valid(value)
        )
          return { code: 'INVALID' }
        const payload = JSON.stringify(value)
        if (Buffer.byteLength(payload) > limit) return { code: 'QUOTA' }
        const current = read(key)
        if (current.code) return current
        if (current.rev !== expectedRev) return { code: 'CONFLICT' }
        const at = Date.now()
        // The revision and authenticated principal are checked in the same atomic SQL statement.
        const { changes } = commit.run(payload, sha(payload), at, key, expectedRev)
        return changes === 1 ? { rev: expectedRev + 1, at } : { code: 'CONFLICT' }
      } catch (error) {
        return { code: error.errcode === 13 || error.errcode === 18 ? 'QUOTA' : 'CORRUPT' }
      }
    },
  }
}
