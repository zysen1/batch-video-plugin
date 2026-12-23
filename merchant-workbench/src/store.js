// Shop formatting follows https://help.shopify.com/en/manual/products/import-export/using-csv
// Listing review uses https://sell.amazon.com/blog/amazon-product-listings
// and the US title guidance at https://sellercentral.amazon.com/seller-forums/discussions/t/2f40628c-eb97-4b24-b983-cb1e331e06dc
const MARKETS = { US: 'Amazon.com', GB: 'Amazon.co.uk', DE: 'Amazon.de', JP: 'Amazon.co.jp' }

const oneLine = (value) =>
  String(value ?? '')
    .replace(/[\s\u0000-\u001f]+/gu, ' ')
    .trim()
const lines = (value) =>
  String(value ?? '')
    .split(/\r\n?|\n/)
    .map(oneLine)
    .filter(Boolean)
const unique = (values) => [...new Set(values.map(oneLine).filter(Boolean))]
const lengthOf = (text) => Array.from(text).length
const limit = (text, max) => Array.from(text).slice(0, max).join('').trimEnd()

function checkDestination(market, channel) {
  if (!Object.hasOwn(MARKETS, market)) throw new RangeError('请选择 US、GB、DE 或 JP 市场')
  if (!['amazon', 'shopify'].includes(channel)) throw new RangeError('请选择 Amazon 或 Shopify')
}

// A change to any demo fact must bypass the prewritten copy. Never borrow sample
// attributes for another SKU, even when its display name matches the example.
const SAMPLE_FACTS = [
  '600 mL',
  'Glacier blue',
  '77 mm diameter × 243 mm height',
  'Folding carry handle',
  'Screw-on lid',
]
function isDemo(product, facts) {
  return (
    product.sku === 'VE-01' &&
    product.brand === 'VELA' &&
    oneLine(product.enName) === 'Insulated Water Bottle' &&
    oneLine(product.name) === '户外保温壶' &&
    facts.length === SAMPLE_FACTS.length &&
    SAMPLE_FACTS.every((fact) => facts.includes(fact))
  )
}

function velaCopy(market, amazon) {
  if (market === 'JP') {
    return {
      title: amazon
        ? 'VELA VE-01 保温ボトル 600mL グレイシャーブルー'
        : 'VELA 保温ボトル 600mL　グレイシャーブルー',
      bullets: [
        '容量600mLで、通勤や休日の散歩のお供に',
        '使わないときはフタの上に折りたためるハンドル',
        '回して開閉するスクリュー式のフタ',
        '淡いグレイシャーブルーのマットな質感',
        '本体は直径77mm、高さ243mm',
      ],
      description: amazon
        ? '淡いグレイシャーブルーの保温ボトルです。移動中はハンドルを立てて手に提げ、デスクに置くときは折りたたんですっきりと。'
        : '朝の駅までの道も、週末の散歩道も。ハンドルを起こして、いつもの飲み物を片手に出かけましょう。淡いブルーのマットな質感が、デスクにもなじみます。',
      seo: amazon
        ? '折りたたみ式ハンドルとスクリュー式のフタ付き。直径77mm、高さ243mmのマット仕上げ'
        : 'VELAの保温ボトルは、折りたたみ式ハンドル付きの600mLサイズ。グレイシャーブルーのマットなボトルを、通勤や散歩に。',
      keywords: amazon
        ? ['水筒', 'マイボトル', '通勤', '散歩', 'アウトドア']
        : ['保温ボトル', '水筒', '600mL', 'グレイシャーブルー'],
    }
  }
  if (market === 'DE') {
    return {
      title: amazon
        ? 'VELA VE-01 Isolierflasche, 600 ml, Gletscherblau'
        : 'VELA Isolierflasche in Gletscherblau, 600 ml',
      bullets: [
        '600 ml Fassungsvermögen für den Weg zur Arbeit oder eine kleine Wanderung',
        'Klappbarer Bügel zum Tragen der Flasche',
        'Schraubdeckel zum Öffnen und Schließen',
        'Mattes Finish in Gletscherblau',
        '77 mm Durchmesser und 243 mm Höhe',
      ],
      description: amazon
        ? 'Die VELA VE-01 ist eine Isolierflasche mit Schraubdeckel. Unterwegs lässt sie sich am Bügel tragen. Am Schreibtisch klappst du den Bügel einfach herunter.'
        : 'Vom ersten Schritt vor die Tür bis zur Pause am See. Klappe den Tragebügel hoch und nimm 600 ml deines Lieblingsgetränks mit. Auf dem Tisch liegt der Bügel wieder flach am Deckel an.',
      seo: amazon
        ? 'Mit klappbarem Tragebügel, Schraubdeckel und matter Oberfläche. Durchmesser 77 mm, Höhe 243 mm'
        : 'Entdecke die VELA Isolierflasche in mattem Gletscherblau. Mit 600 ml Volumen, klappbarem Tragebügel und Schraubdeckel für unterwegs.',
      keywords: amazon
        ? ['Trinkflasche', 'Wasserflasche', 'Wandern', 'Büro', 'Freizeit']
        : ['Isolierflasche', 'Gletscherblau', '600-ml', 'Wandern'],
    }
  }
  const uk = market === 'GB'
  const volume = uk ? '600 ml' : '600 mL'
  const cap = uk ? 'screw-top lid' : 'screw-on lid'
  const handle = uk ? 'foldaway carry handle' : 'folding carry handle'
  return {
    title: amazon
      ? `VELA VE-01 Insulated Water Bottle, ${volume}, Glacier Blue`
      : `VELA Insulated Water Bottle in Glacier Blue, ${volume}`,
    bullets: [
      uk
        ? '600 ml capacity for your commute or a weekend walk'
        : '600 mL capacity for the morning commute or an afternoon hike',
      'Carry handle folds down against the lid between trips',
      uk ? 'Screw-top lid twists off for refills' : 'Screw-on lid twists off for refills',
      'Matte Glacier Blue finish',
      '77 mm in diameter and 243 mm tall',
    ],
    description: amazon
      ? `The VELA VE-01 is an insulated water bottle with a ${handle}. Lift the handle to carry the bottle by hand, then fold it down when you reach your desk.`
      : uk
        ? 'From the station platform to a Sunday walk, take your favourite drink along. Lift the handle to carry the bottle, then fold it down when you stop for a break.'
        : 'From the first block of your morning walk to the last bend in the trail, take your favorite drink along. Flip up the handle to carry it and fold it down when you stop for a break.',
    seo: amazon
      ? `Matte finish with a ${handle} and ${cap}. Measures 77 mm in diameter and 243 mm tall`
      : `Meet the VELA ${volume} insulated water bottle in matte Glacier Blue. A ${handle} and ${cap} make it easy to take along.`,
    keywords: amazon
      ? ['canteen', 'hiking', 'commute', 'office', 'outdoors']
      : ['insulated-bottle', 'glacier-blue', '600-ml', 'outdoors'],
  }
}

export function getStoreCopy(product, market = 'US', channel = 'shopify') {
  checkDestination(market, channel)
  const facts = lines(product.facts)
  const amazon = channel === 'amazon'
  if (isDemo(product, facts)) return velaCopy(market, amazon)

  // Custom products keep the operator's language and wording. The named fields
  // are the sole source of claims. Additional facts go in the description.
  const name = oneLine(product.enName) || oneLine(product.name) || oneLine(product.sku)
  const brand = oneLine(product.brand)
  const includesBrand =
    name.toLowerCase().startsWith(brand.toLowerCase() + ' ') ||
    name.toLowerCase() === brand.toLowerCase()
  const title = [includesBrand ? '' : brand, name].filter(Boolean).join(' ')
  const features = unique(facts)
  const bullets = amazon ? features.slice(0, 5) : features
  const separator = market === 'JP' ? '、' : ' · '
  const description = [title, ...features.slice(0, 2), ...features.slice(bullets.length)]
    .filter(Boolean)
    .join(separator)
  const seo = (amazon ? features : [title, ...features]).join(separator)
  return {
    title,
    bullets,
    description,
    seo: limit(seo, amazon ? 125 : 160),
    keywords: unique([name, ...features.filter((v) => lengthOf(v) <= 36)]).slice(0, 8),
  }
}

function htmlText(value) {
  return oneLine(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
}

function slug(value) {
  return oneLine(value)
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, '-')
    .replace(/^-+|-+$/g, '')
}

// Quotes alone don't prevent spreadsheet formulas. Keep these cells as text.
function cell(value) {
  const plain = oneLine(value)
  return /^[=+@\-＝＋＠－]/u.test(plain) ? "'" + plain : plain
}

function csvCell(value) {
  const text = cell(value)
  return /[",]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text
}

function shopifyDraft(product, copy, handle) {
  // A new, unpublished single-variant draft. Intentionally omit price, stock,
  // images and product category. A landing-page link is not a product image.
  const paragraphs = lines(copy.description)
    .map((p) => `<p>${htmlText(p)}</p>`)
    .join('')
  const list = copy.bullets.map((b) => `<li>${htmlText(b)}</li>`).join('')
  const record = {
    Title: copy.title,
    'URL handle': handle,
    Description: paragraphs + (list ? `<ul>${list}</ul>` : ''),
    Vendor: product.brand,
    Tags: unique(copy.keywords.map(slug)).slice(0, 250).join(', '),
    'Published on online store': 'false',
    Status: 'draft',
    SKU: product.sku,
    'Option1 name': 'Title',
    'Option1 value': 'Default Title',
    'SEO title': limit(copy.title, 70),
    'SEO description': limit(oneLine(copy.seo), 320),
  }
  return (
    [Object.keys(record), Object.values(record)].map((row) => row.map(csvCell).join(',')).join('\r\n') +
    '\r\n'
  )
}

function amazonReview(product, market, copy) {
  const checklist = [
    ['字段', '草稿内容', '核对事项'],
    ['Marketplace', MARKETS[market], '店铺站点与商品类目模板须一致。本表仅供审核，请勿直接上传'],
    ['Seller SKU', product.sku, '对照库存系统与变体关系'],
    ['Brand', product.brand, '与商品和包装上的品牌一致'],
    [
      'Item name',
      copy.title,
      `共 ${lengthOf(copy.title)} 字符，${lengthOf(copy.title) > 75 ? '建议缩短到 75 字符内' : '核对站点及类目限制'}`,
    ],
    [
      'Item highlights',
      copy.seo,
      `共 ${lengthOf(copy.seo)} 字符，${lengthOf(copy.seo) > 125 ? '建议缩短到 125 字符内' : '核实功能与使用场景'}`,
    ],
    ...Array.from({ length: Math.max(5, copy.bullets.length) }, (_, i) => [
      `Bullet point ${i + 1}`,
      copy.bullets[i],
      i > 4 ? '超出五点，建议并入描述' : '逐项核对产品事实，空项可略过',
    ]),
    ['Product description', copy.description, '核对目标语言、单位及性能证据'],
    ['Search terms', copy.keywords.join(' '), '删去重复词、品牌及无关词，核对站点字节限制'],
    ['Product type', '', '按站点选类目，下载对应模板并补充必填属性'],
    ['ASIN / GTIN', '', '检索已有商品，核对识别码或豁免条件'],
    ['Main image', '', '核对商品外观、主图规格及图像使用权'],
    ['Price / Currency', '', '核对币种、售价、运费与税费'],
    ['Quantity / Fulfillment', '', '核对可售库存与履约方式'],
    ['Approval', '', '运营负责人审核后再提交'],
  ]
  return '\uFEFF' + checklist.map((row) => row.map(cell).join('\t')).join('\r\n') + '\r\n'
}

export function exportStore(product, market, channel, copy = getStoreCopy(product, market, channel)) {
  checkDestination(market, channel)
  const title = oneLine(copy.title)
  if (!title) throw new Error('请先填写商品标题')
  const handle = slug(product.sku) || slug(product.id) || slug(title)
  if (!handle) throw new Error('请先填写可识别的 SKU 或商品名')
  const data = {
    title,
    description: copy.description,
    seo: oneLine(copy.seo),
    bullets: copy.bullets.map(oneLine).filter(Boolean),
    keywords: unique(copy.keywords),
  }
  const file = `${limit(handle, 64)}-${market}`
  if (channel === 'amazon') {
    return {
      filename: `${file}-amazon-review.tsv`,
      content: amazonReview(product, market, data),
      mime: 'text/tab-separated-values;charset=utf-8',
    }
  }
  return {
    filename: `${file}-shopify-draft.csv`,
    content: shopifyDraft(product, data, handle),
    mime: 'text/csv;charset=utf-8',
  }
}
