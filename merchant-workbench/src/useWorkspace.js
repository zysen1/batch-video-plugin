import { useLayoutEffect, useMemo, useSyncExternalStore } from 'react'
import { initial, platforms, scenes, validateProject } from './domain.js'
import { services, writers } from './marketing.js'
import { openStore } from './autostore.js'
import { openCompanyStore } from './companyStore.js'

const pages = new Set([
  'home',
  'tools',
  'projects',
  'week',
  'budget',
  'library',
  'studio','cut','daily',
  'creative',
  'radar',
  'social',
  'store',
  'measure',
  ...writers,
  ...Object.keys(services),
])

// Discard unknown navigation from older previews without discarding a valid project.
export function routeFor(route) {
  const id = route?.scene?.id ?? route?.scene
  return {
    page: pages.has(route?.page) ? route.page : 'home',
    channel:
      typeof route?.channel === 'string' && Object.hasOwn(platforms, route.channel)
        ? route.channel
        : 'tiktok',
    scene: scenes.find((s) => s.id === id)?.id ?? scenes[0].id,
  }
}

export async function prepareWorkspace(embedded, host) {
  const company = Boolean(
    embedded && globalThis.document?.querySelector?.('meta[name="merchant-sync"][content="projects"]'),
  )
  const boot = {
    project: typeof initial === 'function' ? initial() : initial,
    resume: routeFor(),
    store: null,
    company,
    rev: 0,
    at: 0,
    status: 'session',
    detail: '仅本次使用，离开前请保存项目。',
  }
  // Desktop frame storage can disappear along with the page, even after a successful write.
  if (embedded && !company) return boot
  let store
  try {
    if (company) {
      store = openCompanyStore(await host)
    } else {
      const seed = globalThis.window?.MERCHANT_SEED
      if (seed !== undefined) {
        // A bad or missing ID must never fall through to the ordinary preview database.
        if (!seed || typeof seed.id !== 'string') throw Error('无效工作区')
        const project = validateProject(seed.project)
        store = await openStore(seed.id)
        boot.project = project
        boot.resume = routeFor(seed.resume)
      } else {
        store = await openStore()
      }
    }
    if (!store) return boot
    const record = await store.read()
    if (!record)
      return {
        ...boot,
        store,
        status: 'ready',
        detail: company ? '将自动同步到企业项目。' : '将在本机自动保存。',
      }
    const project = validateProject(record.value?.project)
    return {
      company,
      project,
      resume: routeFor(record.value.resume ?? record.value.route),
      store,
      rev: record.rev,
      at: record.at,
      status: 'saved',
      detail: company ? '已恢复企业项目。' : '已恢复上次保存在本机的项目。',
    }
  } catch {
    // Never replace an unreadable snapshot with the starter project.
    store?.close()
    return {
      ...boot,
      status: 'error',
      detail: company ? '未能读取企业项目，已暂停同步。' : '未能读取本机存档，已暂停自动保存。',
    }
  }
}

function workspaceQueue(boot) {
  const { store, company } = boot
  const saving = company ? '正在同步企业项目。' : '正在保存到本机。'
  const saved = company ? '已同步企业项目。' : '已自动保存到本机。'
  let snapshot = { status: boot.status, detail: boot.detail, at: boot.at }
  let rev = boot.rev
  let previous = boot.project
  let route = boot.resume
  let pending = null
  let writing = false
  let stopped = !store
  let timer,
    detached = false,
    startedAt = 0
  const listeners = new Set()

  function report(status, detail, at = snapshot.at) {
    if (snapshot.status === status && snapshot.detail === detail && snapshot.at === at) return
    snapshot = { status, detail, at }
    for (const notify of listeners) notify()
  }

  async function flush() {
    clearTimeout(timer)
    timer = undefined
    if (writing || stopped || !pending) return
    writing = true
    try {
      // Only one commit may own rev. While it runs, retain just the newest complete snapshot.
      while (pending) {
        const next = pending
        pending = null
        startedAt = Date.now()
        validateProject(next.project)
        const receipt = await store.write(next, rev)
        rev = receipt.rev
        if (pending) report('saving', saving, receipt.at)
        else report('saved', saved, receipt.at)
      }
    } catch (error) {
      if (company || error?.code === 'CONFLICT' || error?.code === 'CORRUPT') {
        stopped = true
        pending = null
        const companyError =
          {
            CONFLICT: '企业项目已有新版本，请先导出当前项目。',
            QUOTA: '企业项目超过容量限制，请先导出当前项目。',
            INVALID: '企业项目数据未通过检查，请先导出。',
            CORRUPT: '企业项目回执异常，已暂停同步。',
          }[error?.code] || '企业项目同步中断，请先导出当前项目。'
        report(
          'error',
          company
            ? companyError
            : error.code === 'CONFLICT'
              ? '其他窗口已更新，请先导出当前项目。'
              : '本机存档异常，已保留原件。',
        )
      } else {
        report(
          'error',
          error?.code === 'QUOTA' ? '空间不足，请导出项目或减少图片。' : '自动保存失败，请手动保存项目。',
        )
      }
    } finally {
      writing = false
      if (pending && !stopped) void flush()
      else if (detached) store.close()
    }
  }

  function change(project, resume) {
    if (stopped) return
    const next = routeFor(resume)
    if (
      previous === project &&
      next.page === route.page &&
      next.channel === route.channel &&
      next.scene === route.scene
    )
      return
    previous = project
    route = next
    pending = { project, resume: route }
    report('saving', saving)
    // Start the first write without waiting for a timer. Batch rapid edits on slower devices.
    if (writing) return
    const interval = company ? 1000 : 180
    const wait = interval - (Date.now() - startedAt)
    if (wait <= 0 || wait > interval || document.hidden) void flush()
    else if (timer == null) timer = setTimeout(flush, wait)
  }

  const onVisibility = () => {
    if (document.hidden) void flush()
  }
  function subscribe(notify) {
    if (!store) return () => {}
    listeners.add(notify)
    window.addEventListener('pagehide', flush)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      listeners.delete(notify)
      if (listeners.size) return
      window.removeEventListener('pagehide', flush)
      document.removeEventListener('visibilitychange', onVisibility)
      void flush()
      // React Strict Mode immediately re-subscribes during the initial mount.
      queueMicrotask(() => {
        if (!listeners.size) {
          detached = true
          if (!writing) store.close()
        }
      })
    }
  }
  return { subscribe, get: () => snapshot, change }
}

export function useWorkspace(boot, project, resume) {
  const queue = useMemo(() => workspaceQueue(boot), [boot])
  const state = useSyncExternalStore(queue.subscribe, queue.get, queue.get)
  useLayoutEffect(() => {
    queue.change(project, resume)
  }, [queue, project, resume])
  return state
}
