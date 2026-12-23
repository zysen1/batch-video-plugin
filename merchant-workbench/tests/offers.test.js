import test from 'node:test'
import assert from 'node:assert/strict'
import { compose } from '../src/offers.js'
import { demo, markets } from '../src/domain.js'

const tasks = {
  ads: 3,
  creator: 2,
  email: 3,
  reply: 3,
  wholesale: 2,
  seo: 2,
  ugc: 2,
}
const gift = Object.freeze({
  sku: 'G-42',
  name: '云纹礼盒',
  enName: 'Cloud Gift Box',
  brand: 'Kiri',
  facts: 'Lavender finish\n15 cm\n成本 1234\nUnit cost 1234',
  offerPrice: '$24.95',
  variableCost: '1234',
  audience: 'SECRET-AUDIENCE',
  url: 'https://shop.example/gift?variant=42',
})
function visit(product, market, callback) {
  for (const [kind, count] of Object.entries(tasks)) {
    const start = compose(product, market, kind)
    assert.equal(start.options.length, count)
    assert.deepEqual(start, compose(product, market, kind, start.options[0]))
    assert.deepEqual(start, compose(product, market, kind, '过期选项'))
    const results = start.options.map((option) => {
      const r = compose(product, market, kind, option)
      assert.ok(r.title.includes(option))
      assert.ok(r.note.length > 0 && r.text.length > 0)
      assert.doesNotMatch(r.text, /undefined|null|\[object Object\]/u)
      callback(r, kind, option)
      return r.text
    })
    assert.equal(new Set(results).size, count)
  }
}

test('Each of 17 choices produces a distinct localized draft in each market', () => {
  for (const market of Object.keys(markets)) {
    visit(demo, market, ({ text, note }, kind, option) => {
      assert.match(text, /VELA/)
      if (market !== 'JP') assert.doesNotMatch(text, /\p{Script=Han}/u)
      else assert.match(text, /[ぁ-ゖァ-ヺ]/u)
      assert.doesNotMatch(
        text,
        /户外保温壶|[0-9]+ (hours|Stunden)|防漏|漏れない|leakproof|auslaufsicher|stainless steel/iu,
      )
      if (option === '弃购') assert.match(note, /购物车链接/u)
      if (kind === 'ugc') assert.equal(text.split('\n').length, 4)
    })
  }
  assert.match(compose(demo, 'GB', 'email', '弃购').text, /basket/)
  assert.match(compose(demo, 'US', 'email', '弃购').text, /cart/)
  assert.match(compose(demo, 'DE', 'ads').text, /Isolierflasche/)
  assert.match(compose(demo, 'JP', 'seo').text, /保温ボトル/)
})

test('Merchant data never inherits example copy, private cost or the operator’s Chinese notes', () => {
  for (const market of Object.keys(markets)) {
    visit(gift, market, ({ text }) => {
      assert.match(text, /Kiri Cloud Gift Box/)
      assert.doesNotMatch(text, /VELA|Flasche|ボトル|Glacier|backpack|bottle|云纹|成本|1234|SECRET-AUDIENCE/i)
      if (market === 'JP' || market === 'DE') assert.doesNotMatch(text, /Lavender finish/)
    })
  }
  assert.match(compose(gift, 'US', 'reply').text, /\$24\.95/)
  assert.match(compose(gift, 'US', 'ads').text, /Lavender finish/)
  assert.match(compose(gift, 'US', 'ads').text, /variant=42/)
  const overridden = { ...demo, ...gift, facts: '15 cm' }
  assert.doesNotMatch(compose(overridden, 'DE', 'ads').text, /VELA|Flasche|Bügel/)
})

test('Missing translations and placeholder links have a visible operator reminder', () => {
  const item = { name: '陶瓷礼盒', enName: '本地名称', brand: '青瓷', facts: '蓝色\n不公开价格' }
  for (const market of Object.keys(markets)) {
    visit(item, market, ({ text, note }) => {
      assert.match(note, /目标市场商品名/u)
      assert.match(text, /\[.+?\]/u)
      assert.doesNotMatch(text, /陶瓷礼盒|本地名称|青瓷|蓝色|不公开价格/u)
    })
  }
  assert.match(compose({ ...item, enName: 'お茶のギフトセット' }, 'JP', 'ads').text, /お茶のギフトセット/)
  assert.doesNotMatch(
    compose({ ...item, enName: 'お茶のギフトセット' }, 'GB', 'ads').text,
    /お茶のギフトセット/,
  )
})

test('Names are not double-branded. Unusable prices and links are suppressed', () => {
  const item = {
    ...gift,
    enName: 'KIRI – Cloud Gift Box',
    offerPrice: '$24.95\nMargin 75%',
    url: 'https://user:pass@foo.example/product',
  }
  const ad = compose(item, 'US', 'ads')
  assert.match(ad.text, /KIRI – Cloud Gift Box/)
  assert.equal(ad.text.toLowerCase().match(/kiri/g).length, 1)
  assert.doesNotMatch(ad.text, /Margin|24\.95|pass|foo\.example/)
  assert.doesNotMatch(compose({ ...item, url: 'javascript:alert(1)' }, 'US', 'ads').text, /javascript|alert/i)
  assert.match(compose({ ...item, offerPrice: '29,99 €' }, 'DE', 'reply').text, /29,99 €/u)
  assert.match(compose({ ...item, offerPrice: '2,980円' }, 'JP', 'reply').text, /2,980円/u)
  ad.options.pop()
  assert.equal(compose(item, 'US', 'ads').options.length, 3)
  assert.throws(() => compose(item, 'US', 'toString'), RangeError)
  assert.throws(() => compose(item, 'other', 'ads'), RangeError)
})

test('Scene ads are written for the product named by the merchant across all four markets', () => {
  const categories = [
    ['Cloud Pattern Gift Box', '云纹礼品纸盒', /open the box/],
    ['Desk Storage Bin', '桌面收纳盒', /guests/],
    ['City Backpack', '双肩包', /packing/],
    ['Trail Jacket', '运动夹克', /closet/],
    ['USB-C Charger', '充电器', /battery/],
    ['Clear Phone Case', '手机壳', /café/],
    ['Water Bottle 750 mL', '运动水杯', /refill/],
    ['Dog Leash', '遛狗绳', /tail/],
    ['Cat Toy', '猫咪玩具', /Playtime/],
  ]
  const scene = (product, market) => compose(product, market, 'ads', '场景').text.split('\n')[0]
  for (const market of Object.keys(markets)) {
    const hooks = categories.map(([enName, name, us]) => {
      const hook = scene({ enName }, market)
      assert.equal(hook, scene({ name }, market))
      assert.notEqual(hook, scene({}, market))
      if (market === 'US') assert.match(hook, us)
      if (market === 'JP') assert.match(hook, /[ぁ-ゖァ-ヺ]/u)
      else assert.doesNotMatch(hook, /\p{Script=Han}/u)
      return hook
    })
    assert.equal(new Set(hooks).size, categories.length)
    assert.doesNotMatch(
      compose({ ...gift, enName: 'Cloud Pattern Gift Box' }, market, 'ads').text,
      /VE(LA|-01)|handle|backpack/i,
    )
  }
  assert.equal(scene({ enName: 'Geschenkbox' }, 'DE'), scene({ enName: 'Cloud Pattern Gift Box' }, 'DE'))
  assert.equal(scene({ enName: 'ギフトボックス' }, 'JP'), scene({ enName: 'Cloud Pattern Gift Box' }, 'JP'))
})

test('Accessory names and incidental mentions never trigger a main product scene', () => {
  const first = (p) => compose(p, 'US', 'ads').text.split('\n')[0]
  const generic = first({})
  for (const enName of [
    'Water Bottle Brush',
    'Charger Repair Kit',
    'Rug',
    'Gift Box Labels',
    'Backpack Cover',
    'Dog Toy Cleaner',
  ]) {
    assert.equal(first({ enName, brand: 'Gift Box', facts: 'Water Bottle', audience: 'Cat Toy' }), generic)
  }
})
