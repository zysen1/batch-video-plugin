// Work on one local image at a time. A fresh alpha canvas keeps cutouts transparent.
async function webp(src, edge, quality) {
  const img = new Image()
  img.src = src
  await img.decode()
  const canvas = document.createElement('canvas')
  const scale = Math.min(1, edge / Math.max(img.naturalWidth, img.naturalHeight))
  canvas.width = Math.max(1, Math.round(img.naturalWidth * scale))
  canvas.height = Math.max(1, Math.round(img.naturalHeight * scale))
  try {
    const ctx = canvas.getContext('2d', { alpha: true })
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    return canvas.toDataURL('image/webp', quality)
  } finally {
    canvas.width = canvas.height = 0
  }
}

function pack(project, mode) {
  const json = JSON.stringify(project)
  return { json, mode, bytes: new TextEncoder().encode(json).byteLength }
}

const localImage = /^data:image\/(?:png|jpeg|webp);base64,[a-z0-9+/=]+$/i

export async function fitProject(s, limit = 25 * 1024 * 1024, compress = webp) {
  // Count ASCII data URLs separately so a large archive needn't be materialized in memory.
  const products = s.products.map((p) => ({ ...p, images: [] }))
  const copy = { ...s, products }
  const text = pack(copy, 'text')
  let bytes = text.bytes
  const images = []
  for (const [i, product] of s.products.entries()) {
    const list = products[i].images
    for (const [index, src] of product.images.entries()) {
      if (!localImage.test(src)) return text
      bytes += src.length + 2 + (index ? 1 : 0)
      list.push(src)
      images.push({ list, index, src })
    }
  }
  if (bytes <= limit) return pack(s, 'original')
  if (text.bytes >= limit) return text

  // Re-encode from originals, largest first. Stop once the remaining originals fit.
  images.sort((a, b) => b.src.length - a.src.length)
  for (const [edge, quality] of [
    [1400, 0.85],
    [900, 0.76],
    [512, 0.68],
  ]) {
    for (const { list, index, src } of images) {
      let encoded
      try {
        encoded = await compress(src, edge, quality)
      } catch {
        continue // Keep undecodable originals if the other savings suffice.
      }
      const previous = list[index]
      if (!localImage.test(encoded) || encoded.length >= previous.length) continue
      list[index] = encoded
      bytes -= previous.length - encoded.length
      if (bytes <= limit) return pack(copy, 'compressed')
    }
  }
  // Preserve every draft and report, even when the text alone exceeds the import limit.
  return text
}
