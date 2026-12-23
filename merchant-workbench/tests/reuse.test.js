import test from 'node:test'
import assert from 'node:assert/strict'
import { demo } from '../src/domain.js'
import { compose } from '../src/offers.js'
import { adReference, editVersion, scopedAd, speechVersion } from '../src/reuse.js'

const product = {
  id: 'cloud',
  sku: 'C-11',
  name: '礼品盒',
  enName: 'Cloud Gift Box',
  brand: 'Sky',
  facts: 'Wave pattern',
  url: 'https://shop.example/gift?variant=green',
  offerPrice: '$29.99',
}
const ad = {
  text: 'From flat to festive.\nFold the corners.\nShop now → https://shop.example/gift #gift',
  option: '细节',
  productId: 'cloud',
  market: 'US',
}
const script = (state, source = ad, style = '真人演示') => speechVersion(product, 'US', style, state, source)

test('Reused ads keep a local four-beat script and the full source in four markets', () => {
  for (const market of ['US', 'GB', 'DE', 'JP']) {
    for (const option of ['场景', '细节', '顾虑']) {
      const text = compose(demo, market, 'ads', option).text
      for (const style of ['真人演示', '日常开箱']) {
        const result = speechVersion(demo, market, style, {}, { text, option })
        const lines = result.value.split('\n')
        assert.equal(lines.length, 4)
        assert.match(lines[0], /^0[–〜]3/)
        assert.match(lines[3], /^12[–〜]15/)
        assert.ok(
          lines[style === '真人演示' ? 0 : 2].includes(
            text.split('\n')[0].split(/(?<=[.!?])\s+|(?<=[。！？])/u)[0],
          ),
        )
        assert.equal((result.value.match(/VELA/g) || []).length, 1)
        assert.doesNotMatch(result.value, /undefined|https?:|\[product name\]/u)
        assert.equal(result.pending, false)
        assert.deepEqual(adReference(result.active), { 广告角度: option, 广告原稿: text })
      }
    }
  }
})

test('Edited ad and adopted copy both carry through, while links and hashtags stay off the spoken track', () => {
  const result = script({})
  assert.match(result.value, /From flat to festive\./)
  assert.match(result.value, /Sky Cloud Gift Box/)
  assert.match(result.value, /Fold the corners\./)
  assert.match(result.value, /Shop now/)
  assert.doesNotMatch(result.value, /https:|#gift|VELA|handle|trail|29\.99/)
  assert.match(script({}, { ...ad, text: compose(product, 'US', 'ads', '细节').text }).value, /29\.99/)
  assert.match(adReference(result.active).广告原稿, /https:\/\/shop\.example/)
  const pasted = {
    text: 'Hook: A final flourish.\nBody: Bring the edges together.\nCTA: [Shop now](https://shop.example/)',
    option: '场景',
  }
  const line = script({}, pasted)
  assert.match(line.value, /A final flourish\./)
  assert.match(line.value, /Bring the edges together\./)
  assert.doesNotMatch(line.value, /Hook:|Body:|CTA:|https:|\[Shop now\]/)
  assert.match(script({}, { text: 'Small package. Big occasion.', option: '场景' }).value, /Big occasion/)
})

test('An existing manual edit remains active until explicitly replaced. No cross-talk between delivery styles', () => {
  const old = Object.freeze({
    choice: '真人演示',
    versions: Object.freeze({ 真人演示: 'My personal take', 日常开箱: 'Other edit' }),
  })
  const preview = script(old)
  assert.equal(preview.pending, true)
  assert.equal(preview.value, 'My personal take')
  assert.deepEqual(adReference(preview.active), {})
  assert.match(preview.generated, /From flat/)
  const changed = editVersion(old, '真人演示', preview.generated, preview.source)
  assert.equal(old.versions.真人演示, 'My personal take')
  assert.equal(script(changed).pending, false)
  assert.equal(script(changed).value, preview.generated)
  assert.equal(script(changed, ad, '日常开箱').value, 'Other edit')
  assert.equal(script(changed, ad, '日常开箱').pending, true)
  const edited = editVersion(changed, '真人演示', 'A new personal take.', preview.source)
  assert.equal(script(edited).pending, false)
  assert.equal(script(edited).active.text, ad.text)
  assert.equal(script(edited, null).value, 'A new personal take.')
  assert.equal(script(edited, null).active, null)
  assert.equal(script(edited, { ...ad, text: 'Try the new angle.' }).pending, true)
  assert.equal(script(edited, { ...ad, option: '顾虑' }).pending, true)
  assert.equal(script({ versions: { 真人演示: '' } }).value, '')
})

test('Product and market changes, unknown variants and invalid sources fall back to local product copy', () => {
  for (const source of [
    null,
    {},
    { ...ad, productId: 'another' },
    { ...ad, market: 'DE' },
    { ...ad, text: ' ' },
    { ...ad, text: 255 },
    { ...ad, text: 'x'.repeat(10001) },
    { ...ad, option: 'wrong' },
  ]) {
    assert.equal(scopedAd(source, product, 'US'), null)
    assert.equal(script({}, source).value, compose(product, 'US', 'ugc').text)
  }
  assert.equal(speechVersion(demo, 'US', '真人演示', {}, ad).source, null)
  assert.equal(speechVersion(product, 'DE', '真人演示', {}, ad).source, null)
  assert.deepEqual(editVersion({ channel: 'Meta' }, '场景', 'Original'), {
    channel: 'Meta',
    versions: { 场景: 'Original' },
  })
})

test('Long references keep a marked excerpt for model handoff and preserve the full ad for inspection', () => {
  const long = { ...ad, text: 'Opening.\n' + 'one more sentence. '.repeat(400) + '\nShop the design.' }
  const result = script({}, long)
  assert.equal(result.source.text, long.text)
  const ref = adReference(result.active)
  assert.ok(ref.广告原稿节选.length <= 2401)
  assert.match(ref.广告原稿节选, /^Opening\./)
  assert.match(ref.广告原稿节选, /Shop the design\.$/)
  assert.ok(result.value.length < 500)
})
