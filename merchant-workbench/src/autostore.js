// Only this edition's private store is read. Never clear the origin or a sibling app's data.
const prefix = 'marketing:2.1:'
const bucket = 'snapshots'

function failure(code) {
  return Object.assign(
    new Error(
      {
        CORRUPT: '本机存档格式异常，已保留原件。',
        CONFLICT: '另一窗口已更新项目，请先保留当前修改再重新载入。',
        QUOTA: '本机存储空间不足，上一次存档仍保留。',
        CLOSED: '本机存档已关闭。',
      }[code],
    ),
    { code },
  )
}

function storageError(error) {
  return error?.name === 'QuotaExceededError' ||
    error?.name === 'NS_ERROR_DOM_QUOTA_REACHED' ||
    error?.code === 22 ||
    error?.code === 1014
    ? failure('QUOTA')
    : error
}

function checked(record) {
  if (
    !Number.isSafeInteger(record?.rev) ||
    record.rev < 1 ||
    !Number.isSafeInteger(record.at) ||
    record.at < 1 ||
    !Object.hasOwn(record, 'value') ||
    record.value === undefined
  )
    throw failure('CORRUPT')
  return record
}

function next(previous, value, expectedRev) {
  if ((previous?.rev ?? 0) !== expectedRev) throw failure('CONFLICT')
  return checked({ rev: expectedRev + 1, at: Date.now(), value })
}

function indexed(db, key) {
  let closed = false
  function close() {
    closed = true
    db.close()
  }
  db.onversionchange = close
  db.onclose = () => {
    closed = true
  }

  // Keep revision comparison and replacement inside a single readwrite transaction.
  // Completion of put alone does not mean that the transaction has committed.
  function run(write, value, expectedRev) {
    return new Promise((resolve, reject) => {
      if (closed) return reject(failure('CLOSED'))
      if (!db.objectStoreNames.contains(bucket)) return reject(failure('CORRUPT'))
      const tx = db.transaction(bucket, write ? 'readwrite' : 'readonly')
      const store = tx.objectStore(bucket)
      let result, problem
      tx.oncomplete = () => resolve(result)
      tx.onabort = () => reject(storageError(problem || tx.error || new Error('本机存档事务未完成。')))
      tx.onerror = (ev) => {
        problem ||= ev.target.error
      }
      const request = store.openCursor(key)
      request.onsuccess = () => {
        try {
          const cursor = request.result
          result = cursor ? checked(cursor.value) : null
          if (!write) return
          const record = next(result, value, expectedRev)
          store.put(record, key)
          result = { rev: record.rev, at: record.at }
        } catch (error) {
          problem = error
          tx.abort()
        }
      }
    })
  }
  return {
    kind: 'indexeddb',
    read: () => run(false),
    write: (value, rev) => run(true, value, rev),
    close,
  }
}

function connect(factory, database, key) {
  return new Promise((resolve, reject) => {
    const request = factory.open(database)
    let abandoned = false
    const timeout = setTimeout(stop, 4000)
    function stop() {
      clearTimeout(timeout)
      abandoned = true
      // A temporarily blocked database must not turn into a second, empty project.
      resolve(null)
    }
    request.onblocked = stop
    request.onupgradeneeded = (event) => {
      if (abandoned) request.transaction.abort()
      else if (event.oldVersion === 0) request.result.createObjectStore(bucket)
    }
    request.onerror = () => {
      clearTimeout(timeout)
      reject(request.error)
    }
    request.onsuccess = () => {
      clearTimeout(timeout)
      if (abandoned) request.result.close()
      else resolve(indexed(request.result, key))
    }
  })
}

function local(storage, key) {
  let closed = false
  function read() {
    if (closed) throw failure('CLOSED')
    const raw = storage.getItem(key)
    if (raw === null) return null
    try {
      return checked(JSON.parse(raw))
    } catch {
      throw failure('CORRUPT')
    }
  }
  return {
    kind: 'local',
    read: async () => read(),
    async write(value, rev) {
      function commit() {
        const record = next(read(), value, rev)
        const raw = JSON.stringify(record)
        // Catch values that are dropped by JSON.stringify before replacing the prior snapshot.
        checked(JSON.parse(raw))
        storage.setItem(key, raw)
        return { rev: record.rev, at: record.at }
      }
      try {
        // Web Locks serialise the synchronous check + set across cooperating tabs.
        const locks = globalThis.navigator?.locks
        return locks?.request ? await locks.request(key, commit) : commit()
      } catch (error) {
        throw storageError(error)
      }
    },
    close: () => {
      closed = true
    },
  }
}

export async function openStore(id) {
  // Files exported for two different customers must never share a draft, even on file://.
  if (
    id !== undefined &&
    (typeof id !== 'string' || !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(id))
  ) {
    throw failure('CORRUPT')
  }
  const namespace = id === undefined ? prefix : prefix + 'file:' + id.toLowerCase() + ':'
  const database = namespace + 'projects'
  const key = namespace + 'current'
  // Both property access and actual requests may be denied in a sandboxed iframe.
  let storage,
    existing = false
  try {
    storage = globalThis.localStorage
    existing = storage.getItem(key) !== null
  } catch {
    storage = null
  }
  try {
    const factory = globalThis.indexedDB
    if (factory?.open) {
      const store = await connect(factory, database, key)
      if (!store || !existing) return store
      // A prior local fallback stays readable when IndexedDB becomes available again.
      try {
        if (await store.read()) return store
      } catch {
        return store
      }
      store.close()
    }
  } catch (error) {
    if (
      ![
        'SecurityError',
        'NotSupportedError',
        'InvalidStateError',
        'UnknownError',
        'QuotaExceededError',
      ].includes(error?.name)
    )
      return null
  }
  if (!storage) return null
  if (!existing) {
    const probe = namespace + 'probe:' + Math.random().toString(36).slice(2)
    try {
      storage.setItem(probe, '1')
      if (storage.getItem(probe) !== '1') return null
      storage.removeItem(probe)
    } catch (error) {
      if (storageError(error)?.code !== 'QUOTA') return null
    }
  }
  return local(storage, key)
}
