import test from 'node:test'
import assert from 'node:assert/strict'
import {getStoreCopy, exportStore} from '../src/store.js'

const product = Object.freeze({
  id:'vela', sku:'VE-01', name:'户外保温壶', brand:'VELA', enName:'Insulated Water Bottle',
  facts:'600 mL\nGlacier blue\n77 mm diameter × 243 mm height\nFolding carry handle\nScrew-on lid',
  url:'https://example.org/products/ve-01',
})

function readDraft(csv) {
  const [header, row, end] = csv.split('\r\n')
  assert.equal(end, '')
  const keys = header.split(',')
  const values = Array.from((',' + row).matchAll(/,(?:"((?:[^"]|"")*)"|([^,]*))/g),
    match => (match[1] ?? match[2]).replaceAll('""', '"'))
  assert.equal(keys.length, values.length)
  return Object.fromEntries(keys.map((key, index) => [key, values[index]]))
}

test('Demo copy is localized for four markets with no unverified performance claims', () => {
  const expected = {US: '600 mL', GB: '600 ml', DE: 'Isolierflasche', JP: '保温ボトル'}
  for (const [market, phrase] of Object.entries(expected)) {
    const amazon = getStoreCopy(product, market, 'amazon')
    const shopify = getStoreCopy(product, market, 'shopify')
    assert.ok(amazon.title.includes(phrase))
    assert.notEqual(amazon.title, shopify.title)
    assert.notEqual(amazon.description, shopify.description)
    assert.equal(amazon.bullets.length, 5)
    assert.ok(amazon.title.length <= 75 && amazon.seo.length <= 125)
    assert.ok(shopify.title.length <= 70 && shopify.seo.length <= 320)
    for (const copy of [amazon, shopify]) {
      const text = JSON.stringify(copy)
      assert.match(text, /77/)
      assert.match(text, /243/)
      assert.doesNotMatch(text, /\b(?:leakproof|stainless|hours?|stunden|auslaufsicher)\b|時間|漏れ|ステンレス/i)
    }
  }
})

test('Shopify CSV includes a single unpublished draft, dependent variant fields and the user edits', () => {
  const copy = getStoreCopy(product, 'US', 'shopify')
  copy.title = 'Compact, "Blue" Edition'
  copy.bullets[1] = '<script>void 0</script> & "Lid"'
  const draft = exportStore(product, 'US', 'shopify', copy)
  const data = readDraft(draft.content)
  assert.match(draft.filename, /US-shopify-draft\.csv$/)
  assert.match(draft.mime, /^text\/csv/)
  assert.equal(data.Title, copy.title)
  assert.equal(data.SKU, product.sku)
  assert.equal(data['URL handle'], 've-01')
  assert.equal(data.Status, 'draft')
  assert.equal(data['Published on online store'], 'false')
  assert.equal(data['Option1 name'], 'Title')
  assert.equal(data['Option1 value'], 'Default Title')
  assert.equal(data['SEO description'], copy.seo)
  assert.equal(data.Price, undefined)
  assert.equal(data['Inventory quantity'], undefined)
  assert.equal(data['Product image URL'], undefined)
  assert.match(data.Description, /&lt;script&gt;void 0&lt;\/script&gt; &amp; "Lid"/)
  assert.doesNotMatch(data.Description, /<script>/)
  assert.ok(!draft.content.includes(product.url))
})

test('Amazon review TSV preserves all supplied facts and has no invented offer terms', () => {
  const custom = {...product, facts: '300 ml\nPetrol\n90 mm\nHolzgriff\nRund\nMit Schale\nMatt'}
  const copy = getStoreCopy(custom, 'DE', 'amazon')
  assert.deepEqual(copy.bullets, ['300 ml', 'Petrol', '90 mm', 'Holzgriff', 'Rund'])
  assert.match(copy.description, /Mit Schale.*Matt/)
  assert.doesNotMatch(JSON.stringify(copy), /Gletscherblau|600|243/)
  const sheet = exportStore(custom, 'DE', 'amazon', copy)
  assert.match(sheet.filename, /DE-amazon-review\.tsv$/)
  const rows = sheet.content.trim().split('\r\n').map(row => row.split('\t'))
  assert.ok(rows.every(row => row.length === 3))
  const fields = Object.fromEntries(rows)
  assert.equal(fields.Marketplace, 'Amazon.de')
  assert.equal(fields['Item name'], copy.title)
  assert.equal(fields['Item highlights'], copy.seo)
  assert.equal(fields['Bullet point 1'], '300 ml')
  assert.equal(fields['ASIN / GTIN'], '')
  assert.equal(fields['Price / Currency'], '')
  assert.equal(fields['Quantity / Fulfillment'], '')
})

test('Untrusted spreadsheet fields and filenames remain plain text', () => {
  const custom = {
    id:'../x', sku:'../Media / 📅', brand:'=9+2', enName:'Blue', facts:'@ignored\n+SUM(1,2)\r\n-item'
  }
  const result = exportStore(custom, 'GB', 'shopify')
  assert.equal(result.filename, 'media-GB-shopify-draft.csv')
  const data = readDraft(result.content)
  assert.equal(data.Vendor, "'=9+2")
  assert.equal(data.Title, "'=9+2 Blue")
  assert.equal(data['URL handle'], 'media')
  const review = exportStore(custom, 'US', 'amazon')
  assert.match(review.content, /\t'@ignored\t/)
  assert.match(review.content, /\t'\+SUM\(1,2\)\t/)
  assert.throws(() => exportStore({}, 'JP', 'shopify'))
  assert.throws(() => getStoreCopy(product, 'CA', 'amazon'))
  assert.throws(() => getStoreCopy(product, 'US', 'unknown'))
})
