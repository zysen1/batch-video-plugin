// The workbench runs inside the Doubao host's opaque-origin iframe. Only the
// foreground user action should trigger send/open/save. No credentials here.
import { DoubaoExtensions } from '@doubao-dev/doubao-mcp-extensions'
import { App } from '@modelcontextprotocol/ext-apps'

let connecting
const listeners = new Set()
let context = {}

function report(changes = {}) {
  context = { ...context, ...changes }
  for (const change of listeners) change(context)
}

// Only use links the host generated for the source conversation. An artifact's
// URL can be signed, expired, or external. Never fetch it or embed a thumbnail.
function conversationOpener(sdk, conversation) {
  const link = conversation?.openLink
  if (!link || !sdk.deepLink.supports(link)) return null
  return async () => {
    const result = await sdk.deepLink.open(link, { timeout: 12000 })
    if (result?.isError || result?.ok === false) throw Error('无法打开会话')
  }
}

function artifactType(item) {
  const mime = item.file?.contentType || ''
  const name = item.name || ''
  if (item.type === 'video' || /^video\//i.test(mime) || /\.(mp4|m4v|webm|mov)$/i.test(name)) return 'video'
  if (item.type === 'image' || /^image\//i.test(mime) || /\.(png|jpe?g|gif|webp|avif)$/i.test(name)) return 'image'
  if (item.type === 'document' || /\.(md|html?|pdf|csv|docx?|xlsx?|pptx?)$/i.test(name)) return 'document'
  return item.type === 'link' ? 'link' : 'file'
}

const newestFirst = (a, b) => (b.at || 0) - (a.at || 0)

async function start() {
  const app = new App(
    { name: 'spotdesk-marketing', version: '4.6.1' },
    { availableDisplayModes: ['fullscreen'] },
    { autoResize: false },
  )
  const sdk = new DoubaoExtensions(app)
  app.onhostcontextchanged = report
  // The SDK defaults to PostMessageTransport(window.parent, window.parent).
  // This checks event.source even in the host's opaque-origin sandbox.
  await app.connect(undefined, { timeout: 15000 })
  const caps = app.getHostCapabilities() || {}
  report(app.getHostContext())
  console.info('工作台宿主握手完成')
  let lastMessage = -Infinity

  return {
    capabilities: caps,
    async callProject(name, args) {
      if (!sdk.workbench?.callServerTool || !['project_read', 'project_write'].includes(name))
        throw Error('未连接企业项目库')
      return sdk.workbench.callServerTool({ server: 'projects', name, arguments: args }, { timeout: 18000 })
    },
    async recent() {
      const bench = sdk.workbench
      if (!bench?.listConversations) return null
      const result = await bench.listConversations({ limit: 12 }, { timeout: 9000 })
      const items = []
      for (const item of result.items) {
        const open = conversationOpener(sdk, item)
        if (!open) continue
        items.push({
          id: item.conversationId,
          title: item.title?.trim() || '未命名营销任务',
          at: item.updatedAt || item.createdAt,
          busy: item.status === 'in_progress',
          open,
        })
      }
      return items.sort(newestFirst)
    },
    async artifacts(conversationId) {
      const bench = sdk.workbench
      if (!bench?.listArtifacts) return null
      const params = { limit: 24 }
      if (conversationId != null) {
        if (typeof conversationId !== 'string' || !conversationId.trim()) return []
        params.session_id = conversationId
      }
      const result = await bench.listArtifacts(params, { timeout: 9000 })
      const items = []
      for (const item of result.items) {
        const source = item.sourceConversation
        if (!source || (item.state && item.state !== 'active')) continue
        if (params.session_id && source.conversationId !== params.session_id) continue
        // The SDK reserves artifactSchema for future direct artifact navigation.
        const open = conversationOpener(sdk, source)
        if (!open) continue
        items.push({
          id: item.artifactId,
          title: item.name?.trim() || '未命名素材',
          at: item.updatedAt || item.createdAt,
          type: artifactType(item),
          conversationId: source.conversationId,
          open,
        })
      }
      return items.sort(newestFirst)
    },
    async watch(visit) {
      if (sdk.pageVisibility?.isSupported()) return sdk.pageVisibility.onPageVisit(visit)
    },
    async send(text, imageDataURL) {
      if (!caps.message || (Object.keys(caps.message).length && !caps.message.text)) {
        throw new Error('当前宿主不支持提交文字，请复制任务到豆包输入框。')
      }
      if (typeof text !== 'string' || !text.trim() || text.length > 20000) {
        throw new Error('请填写 1 至 20000 个字符的任务。')
      }
      const content = [{ type: 'text', text }]
      if (imageDataURL) {
        if (!caps.message.image) {
          throw new Error('当前豆包版本不支持附图。请取消附图后发送，或在输入框手动添加图片。')
        }
        const match = /^data:(image\/(?:png|jpe?g|webp|gif));base64,/i.exec(imageDataURL)
        if (!match) throw new Error('附图仅支持 PNG、JPEG、WebP 或 GIF。请更换图片或取消附图。')
        const data = imageDataURL.slice(match[0].length)
        if (data.length > 4 * 1024 * 1024) throw new Error('图片超过 3 MB，请压缩后再发送或取消附图。')
        if (!data || data.length % 4 || !/^[A-Za-z0-9+/]*={0,2}$/.test(data)) {
          throw new Error('附图数据不完整，请重新选择图片或取消附图。')
        }
        content.push({
          type: 'image',
          mimeType: match[1].toLowerCase().replace('image/jpg', 'image/jpeg'),
          data,
        })
      }
      const now = performance.now()
      if (now - lastMessage < 2000) throw new Error('请间隔两秒再提交任务。')
      lastMessage = now
      let result
      try {
        result = await app.sendMessage({ role: 'user', content })
      } catch {
        // A timeout can occur after the host accepted a message. Never replay.
        throw new Error('未确认任务状态，请先检查豆包会话，避免重复发送。')
      }
      const status = result?._meta?.['doubao/message']?.status
      if (result?.isError || status === 'cancelled') throw new Error('豆包取消或拒绝了本次任务。')
      if (status === 'drafted') throw new Error('已填入豆包草稿，请在输入框中确认发送。')
      return { status: status || 'accepted' }
    },
    async open(url) {
      if (!caps.openLinks) throw new Error('当前宿主不支持打开链接。')
      const dest = new URL(url)
      if (dest.protocol !== 'https:' || dest.username || dest.password) {
        throw new Error('仅支持不含登录凭据的 HTTPS 链接。')
      }
      const result = await app.openLink({ url: dest.href })
      if (result?.isError) throw new Error('未能打开链接，请检查宿主权限。')
      return result
    },
    async save(filename, mime, base64) {
      if (!caps.downloadFile) throw new Error('当前宿主不支持文件下载。')
      const name = String(filename).trim()
      if (!name || name === '.' || name === '..' || /[\\/:*?"<>|\x00-\x1F]/.test(name)) {
        throw new Error('导出文件名不能含路径或特殊字符。')
      }
      const blob = String(base64).replace(/^data:[^,]*;base64,/i, '')
      const size = (blob.length / 4) * 3 - (blob.endsWith('==') ? 2 : blob.endsWith('=') ? 1 : 0)
      if (size > 25 * 1024 * 1024) throw new Error('单份文件超过豆包 25 MiB 上限，请分批导出。')
      if (!blob || blob.length % 4 || !/^[A-Za-z0-9+/]*={0,2}$/.test(blob)) {
        throw new Error('导出文件无效，请重新生成。')
      }
      const result = await app.downloadFile({
        contents: [
          {
            type: 'resource',
            resource: {
              uri: 'file:///' + encodeURIComponent(name),
              mimeType: mime || 'application/octet-stream',
              blob,
            },
          },
        ],
      })
      if (result?.isError) throw new Error('文件下载已取消或被拒绝。')
      return result
    },
  }
}

// Top-level web preview has no host. Concurrent calls share one initialization.
export async function connectHost(onChange) {
  if (typeof window === 'undefined' || window.parent === window) return null
  if (typeof onChange === 'function') {
    listeners.add(onChange)
    if (Object.keys(context).length) onChange(context)
  }
  // A failed handshake closes its transport. Permit an explicit retry without
  // ever replaying a message or in-flight action.
  connecting ??= start().catch((error) => {
    connecting = undefined
    throw error
  })
  return connecting
}
