import { validateProject } from './domain.js'

// Only application code from the build is executable. Project fields are parsed as
// JSON, including when product descriptions contain HTML or script-like text.
function quoted(data) {
  return JSON.stringify(data)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/\u2028/g, '\\u2028')
    .replace(/\u2029/g, '\\u2029')
}
export function portable(project, resume) {
  validateProject(project)
  if (!window.MERCHANT_BOOT || !window.MERCHANT_THEME) throw Error('请使用完整版创建本机项目。')
  const id =
    crypto.randomUUID?.() ||
    'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (x) => {
      let n = crypto.getRandomValues(new Uint8Array(1))[0] % 16
      return (x === 'y' ? (n & 3) | 8 : n).toString(16)
    })
  const name = project.products.find((p) => p.id === project.active).name.replace(/[<>&]/g, '')
  const start = window.MERCHANT_BOOT.toString().replace(/<\/script/gi, '<\\/script')
  const seed = quoted({ id, project, resume })
  return (
    '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' +
    name +
    ' · 海外营销工作台</title><style>' +
    window.MERCHANT_THEME +
    '</style></head><body><div id="root"></div>' +
    '<script type="application/json" id="merchant-seed">' +
    seed +
    '</script>' +
    '<script>window.MERCHANT_SEED=JSON.parse(document.getElementById("merchant-seed").textContent);window.MERCHANT_THEME=document.querySelector("style").textContent;window.MERCHANT=' +
    quoted(window.MERCHANT) +
    ';window.MERCHANT_ART=' +
    quoted(window.MERCHANT_ART) +
    ';window.MERCHANT_BOOT=' +
    start +
    ';window.MERCHANT_BOOT()</script></body></html>'
  )
}
