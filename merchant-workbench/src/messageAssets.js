// Doubao's ui/message limit applies to the complete UTF-8 JSON params,
// including Base64, filenames, the task text and all content block metadata.
export const MESSAGE_LIMIT = 5 * 1024 * 1024
export const MAX_ATTACHMENTS = 19 // one of 20 blocks is reserved for text
const tooLarge = '文字与素材编码后超过 5 MiB。请压缩或减少素材，或复制任务到豆包并手动添加原文件。'

const formats = {
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  txt: 'text/plain',
  mp4: 'video/mp4',
  mov: 'video/quicktime',
  webm: 'video/webm',
  zip: 'application/zip',
}

export function messageBytes(content) {
  return new TextEncoder().encode(JSON.stringify({ role: 'user', content })).byteLength
}

function attachmentBlock(item, caps, index) {
  const url = typeof item === 'string' ? item : item?.dataURL
  const prefix = typeof url === 'string' && /^data:([\w.+-]+\/[\w.+-]+)(?:;charset=utf-8)?;base64,/i.exec(url)
  if (!prefix) throw Error('素材数据无效，请重新选择本地文件。')
  const data = url.slice(prefix[0].length)
  if (data.length > MESSAGE_LIMIT) throw Error(tooLarge)
  if (!data || data.length % 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(data))
    throw Error('素材数据不完整，请重新选择文件。')
  const mimeType = prefix[1].toLowerCase().replace('image/jpg', 'image/jpeg')
  if (/^image\/(?:png|jpeg|webp|gif)$/.test(mimeType)) {
    if (!caps.image) throw Error('当前豆包不支持工作台附图。请复制任务并在豆包输入框手动添加图片。')
    return { type: 'image', mimeType, data }
  }
  if (!caps.resource) throw Error('当前豆包不支持工作台附加文件。请复制任务并在豆包输入框手动添加原文件。')
  const name = typeof item?.name === 'string' ? item.name.trim() : ''
  if (!name || /[\\/:*?"<>|\x00-\x1F\x7F\u202A-\u202E\u2066-\u2069]/.test(name))
    throw Error('附件名称不能包含路径或特殊字符，请重命名后重新选择。')
  const ext = name.match(/^.+\.([a-z0-9]+)$/i)?.[1].toLowerCase()
  const fileType = mimeType === 'application/x-zip-compressed' ? 'application/zip' : mimeType
  if (!Object.hasOwn(formats, ext) || formats[ext] !== fileType)
    throw Error('请检查文件类型和扩展名。支持商品图片、PDF、DOCX、TXT、MP4、MOV、WebM 和 ZIP。')
  // Scope duplicate filenames to separate attachments. No absolute file path,
  // blob URL, or local filesystem access is needed by the receiving host.
  const uri = 'attachment://workbench/' + index + '/' + encodeURIComponent(name)
  return { type: 'resource', resource: { uri, mimeType: formats[ext], blob: data } }
}

export function buildContent(text, attachments, messageCaps) {
  if (!messageCaps || (Object.keys(messageCaps).length && !messageCaps.text))
    throw Error('当前宿主不支持提交文字，请复制任务到豆包输入框。')
  if (typeof text !== 'string' || !text.trim() || text.length > 20000)
    throw Error('请填写 1 至 20000 个字符的任务。')
  const items = attachments == null ? [] : Array.isArray(attachments) ? attachments : [attachments]
  if (items.length > MAX_ATTACHMENTS)
    throw Error('一次最多附加 ' + MAX_ATTACHMENTS + ' 项素材，请减少后再提交。')
  const content = [{ type: 'text', text }]
  let encoded = 0
  for (const item of items) {
    const block = attachmentBlock(item, messageCaps, content.length)
    encoded += (block.data ?? block.resource.blob).length
    if (encoded > MESSAGE_LIMIT) throw Error(tooLarge)
    content.push(block)
  }
  if (messageBytes(content) > MESSAGE_LIMIT) throw Error(tooLarge)
  return content
}
