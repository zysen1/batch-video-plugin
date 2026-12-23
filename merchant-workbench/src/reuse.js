import { compose } from './offers.js'

// Writer receives only the current product and market. Imported handoffs may
// also carry explicit scope fields, which must agree with that selection.
export function scopedAd(ad, product, market) {
  if (
    typeof ad?.text !== 'string' ||
    !ad.text.trim() ||
    ad.text.length > 10000 ||
    !['场景', '细节', '顾虑'].includes(ad.option) ||
    (ad.productId != null && ad.productId !== product.id) ||
    (ad.market != null && ad.market !== market)
  )
    return null
  return { text: ad.text.trim(), option: ad.option, productId: product.id, market }
}

const defaults = {
  US: ['Watch this part up close.', 'See the details.'],
  GB: ['Watch this part up close.', 'See the details.'],
  DE: ['Schau dir diesen Schritt genau an.', 'Mehr dazu auf der Produktseite.'],
  JP: ['手元をアップで見てみましょう。', '詳しくは商品ページへ。'],
}

// An offline cut uses the merchant's actual lines. Keep the unabridged source
// for review, and leave links, hashtags and editorial labels out of speech.
function spokenLines(text) {
  return text
    .replace(/\[([^\]\n]+)\]\(https?:\/\/[^)]+\)/giu, '$1')
    .replace(/(?:https?:\/\/|www\.)\S+|#[\p{L}\p{N}_]+|[*#`]|[→➡]/giu, '')
    .split(/\r?\n+/u)
    .map((s) =>
      s
        .trim()
        .replace(
          /^(?:标题|正文|广告语|口播|开场|行动提示|行动号召|hook|headline|title|body|caption|cta|text|見出し|本文|Überschrift)\s*[:：]\s*/iu,
          '',
        )
        .replace(/^[\s•-]+|[\s•-]+$/gu, ''),
    )
    .filter((s) => /[\p{L}\p{N}]/u.test(s))
}

const sentences = (s) => s.split(/(?<=[.!?])\s+|(?<=[。！？])/u).filter(Boolean)
const cta =
  /^(?:(?:shop|buy|tap|order|explore|discover|click|learn|view|see|find out|check it out|jetzt|mehr|entdecken|produktdetails|details ansehen)\b|詳しく|商品を詳しく|今すぐ)/iu
const timing = /^\d+[–〜]\d+\s*(?:s|秒)\s+/u

function cut(product, market, style, source, fallback) {
  const lines = spokenLines(source.text)
  if (!lines.length) return fallback
  const unboxing = style === '日常开箱'
  const open = compose(product, market, 'ugc', '日常开箱').text.split('\n')
  const [first, boxLine] = open.map((line) => line.replace(timing, ''))
  const [demo, more] = defaults[market]
  const pieces = lines.length === 1 ? sentences(lines[0]) : lines
  const hook = pieces.shift()
  const action = pieces.length && cta.test(pieces.at(-1)) ? pieces.pop() : more
  // A merchant may intentionally remove the price for evergreen copy.
  const offer =
    product.offerPrice && !source.text.includes(product.offerPrice) ? { ...product, offerPrice: '' } : product
  const title = compose(offer, market, 'ads', '场景').text.split('\n')[1]
  const name = title.replace(/\s*·\s*/gu, ', ')
  const productLine =
    market === 'DE' ? `Das ist ${name}.` : market === 'JP' ? `${name}です。` : `Here’s the ${name}.`
  const details = pieces.filter((line) => line !== title)
  const speech = unboxing ? [first, boxLine, hook, action] : [hook, productLine, details[0] || demo, action]
  return fallback
    .split('\n')
    .map((line, i) => {
      const stamp = line.match(timing)?.[0] || ''
      const words = speech[i].replace(/\s*·\s*/gu, market === 'JP' ? '、' : ', ')
      const parts = sentences(words)
      const long = market === 'JP' ? words.length > 23 : words.split(/\s+/u).length > (i === 2 ? 14 : 10)
      return stamp + (long && parts.length > 1 ? parts[0] : words)
    })
    .join('\n')
}

export function speechVersion(product, market, option, state, ad) {
  const source = scopedAd(ad, product, market)
  const base = compose(product, market, 'ugc', option).text
  const generated = source ? cut(product, market, option, source, base) : base
  const saved = state.versions?.[option]
  const edited = typeof saved === 'string'
  const prior = scopedAd(state.adOrigins?.[option], product, market)
  const sameSource = prior && source && prior.option === source.option && prior.text === source.text
  const pending = Boolean(source && edited && saved !== generated && !sameSource)
  return { source, generated, pending, active: pending ? null : source, value: edited ? saved : generated }
}

export function editVersion(state, option, text, source) {
  const next = { ...state, versions: { ...state.versions, [option]: text } }
  if (source !== undefined) next.adOrigins = { ...state.adOrigins, [option]: source }
  return next
}

export function adReference(source) {
  if (!source) return {}
  const long = source.text.length > 2400
  return {
    广告角度: source.option,
    [long ? '广告原稿节选' : '广告原稿']: long
      ? source.text.slice(0, 1800) + '…' + source.text.slice(-600)
      : source.text,
  }
}
