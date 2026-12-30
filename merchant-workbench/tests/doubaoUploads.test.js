import test from 'node:test'
import assert from 'node:assert/strict'
import { App, McpUiMessageRequestSchema } from '@modelcontextprotocol/ext-apps'
import { connectHost } from '../src/doubao.js'
import { buildContent, MAX_ATTACHMENTS, MESSAGE_LIMIT, messageBytes } from '../src/messageAssets.js'

const caps = { text: {}, image: {}, resource: {} }
const title = '制作商品视频与图文'
const image = 'data:image/png;base64,iVBORw0KGgo='
const second = 'data:image/jpg;base64,/9j/2Q=='
const pdf = { name: '规格 表.pdf', dataURL: 'data:application/pdf;base64,JVBERi0=' }

test('Legacy text and single photo calls work, ordered image blocks stay separate from text', () => {
  const text = { type: 'text', text: title }
  const first = { type: 'image', data: 'iVBORw0KGgo=', mimeType: 'image/png' }
  for (const empty of [null, undefined, []]) assert.deepEqual(buildContent(title, empty, {}), [text])
  assert.deepEqual(buildContent(title, image, caps), [text, first])
  assert.deepEqual(buildContent(title, [image, { name: '细节图.jpg', dataURL: second }], caps), [
    text,
    first,
    { type: 'image', data: '/9j/2Q==', mimeType: 'image/jpeg' },
  ])
})

test('Named resources use embedded blobs and scoped filenames with no local path', () => {
  const files = [
    pdf,
    { ...pdf, path: '/private/elsewhere/规格 表.pdf' },
    {
      name: '资料.docx',
      dataURL: 'data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64,UEsDBA==',
    },
    { name: '说明.TXT', dataURL: 'data:text/plain;charset=utf-8;base64,QQ==' },
    { name: '样片.mp4', dataURL: 'data:video/mp4;base64,AAAA' },
    { name: '样片.MOV', dataURL: 'data:video/quicktime;base64,AAAA' },
    { name: '样片.webm', dataURL: 'data:video/webm;base64,AAAA' },
    { name: '素材.zip', dataURL: 'data:application/x-zip-compressed;base64,UEsDBA==' },
  ]
  const content = buildContent(title, [image, ...files], caps)
  const params = { role: 'user', content }
  assert.deepEqual(McpUiMessageRequestSchema.parse({ method: 'ui/message', params }).params, params)
  assert.equal(content.length, files.length + 2)
  assert.notEqual(content[2].resource.uri, content[3].resource.uri)
  for (const [index, { name, dataURL }] of files.entries()) {
    const block = content[index + 2]
    assert.equal(block.type, 'resource')
    assert.equal(decodeURIComponent(new URL(block.resource.uri).pathname.split('/').at(-1)), name)
    assert.equal(block.resource.blob, dataURL.split(',')[1])
  }
  assert.equal(content.at(-1).resource.mimeType, 'application/zip')
  assert.doesNotMatch(JSON.stringify(content), /private|file:|data:/)
})

test('Unsupported content, empty blocks, local paths and incorrect file types fail as a batch', () => {
  assert.throws(() => buildContent(title, [], undefined), /文字/)
  assert.throws(() => buildContent(title, [image], { image: {} }), /文字/)
  assert.throws(() => buildContent(title, [image], {}), /附图/)
  assert.throws(() => buildContent(title, [image, pdf], { text: {}, image: {} }), /附加文件/)
  assert.throws(() => buildContent(title, [pdf, image], { text: {}, resource: {} }), /附图/)
  for (const bad of [
    '',
    null,
    false,
    {},
    'file:///Users/example/p.png',
    'blob:local',
    'data:image/png;base64,',
    'data:image/png;base64,====',
    'data:image/png;base64,QQ',
    'data:image/png;base64,ab%a',
    'data:image/svg+xml;base64,AAAA',
    { ...pdf, name: '../spec.pdf' },
    { ...pdf, name: 'C:\\temp\\spec.pdf' },
    { ...pdf, name: 'spec.mov' },
    { ...pdf, name: 'spec.pdf.exe' },
    { ...pdf, name: 'spec\u202epdf.exe' },
    { ...pdf, name: 'spec\n.pdf' },
  ])
    assert.throws(() => buildContent(title, [image, bad], caps))
})

test('Checks text length, 20-block total and complete UTF-8 JSON at the exact 5 MiB boundary', () => {
  assert.throws(() => buildContent(' ', [], caps), /20000/)
  assert.throws(() => buildContent('字'.repeat(20001), [], caps), /20000/)
  const many = Array(MAX_ATTACHMENTS).fill(image)
  assert.equal(buildContent('字'.repeat(20000), many, caps).length, 20)
  assert.throws(() => buildContent(title, [...many, image], caps), /19/)

  const plain = title + '\n“🌍”"'
  const src = 'data:image/png;base64,'
  const base = buildContent(plain, [src + 'AAAA', src + 'AAAA'], caps)
  const remaining = MESSAGE_LIMIT - Buffer.byteLength(JSON.stringify({ role: 'user', content: base }))
  // Both attachments must grow by whole Base64 groups. Use text for the final 0–7 bytes.
  const pair = Array(2).fill(src + 'AAAA'.repeat(1 + Math.floor(remaining / 8)))
  const exact = plain + ' '.repeat(remaining % 8)
  assert.equal(messageBytes(buildContent(exact, pair, caps)), MESSAGE_LIMIT)
  assert.throws(() => buildContent(exact + 'a', pair, caps), /5 MiB/)
  assert.throws(() => buildContent(plain, [...pair, image], caps), /5 MiB/)
})

test('The SDK only sends after all checks pass, never retries an uncertain receipt', async (t) => {
  const calls = []
  const original = globalThis.window
  globalThis.window = { parent: {} }
  t.after(() => {
    if (original === undefined) delete globalThis.window
    else globalThis.window = original
  })
  t.mock.method(App.prototype, 'connect', async () => {})
  t.mock.method(App.prototype, 'getHostContext', () => ({}))
  t.mock.method(App.prototype, 'getHostCapabilities', () => ({ message: { text: {}, image: {} } }))
  t.mock.method(App.prototype, 'sendMessage', async (params) => {
    calls.push(params)
    throw Error('unknown')
  })
  const api = await connectHost()
  await assert.rejects(api.send(title, [image, pdf]), /附加文件/)
  assert.equal(calls.length, 0)
  await assert.rejects(api.send(title, [image, second]), /未确认任务状态/)
  assert.deepEqual(calls, [{ role: 'user', content: buildContent(title, [image, second], caps) }])
  await assert.rejects(api.send(title, [image, second]), /间隔两秒/)
  assert.equal(calls.length, 1)
})
