import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  listingPrice,
  switchListing,
  planFor,
  planText,
  goals,
  services,
  writers,
  serviceRequest,
} from '../src/marketing.js'
import { compose } from '../src/offers.js'
import { demo, initial, validateProject, context } from '../src/domain.js'
test('A 7-day goal only links to real options. Agenda progress is independent', () => {
  for (const goal of Object.keys(goals)) {
    const plan = planFor({ goal, [goal]: [1, 5, 1, '3', -2, 8] })
    assert.equal(plan.tasks.length, 7)
    assert.deepEqual(plan.checks, [1, 5])
    assert.equal(planText(demo, 'DE', { goal }).match(/第 \d 天/g).length, 7)
    for (const [kind, , , opt] of plan.tasks)
      if (opt) {
        assert.ok(writers.includes(kind))
        assert.ok(compose(demo, 'US', kind).options.includes(opt))
      }
  }
  assert.equal(planFor({ goal: 'missing', repeat: [2] }).goal, 'launch')
})
test('Listing name, link and confirmed retail price belong to a market', () => {
  assert.equal(listingPrice('15,95', 'DE'), '15,95 €')
  assert.equal(listingPrice('100.50', 'JP'), '')
  assert.equal(listingPrice('300', 'US'), '$300.00')
  const us = { ...demo, id: 'real', enName: 'Cloud Pattern', url: 'https://us.example/shop', price: '300' }
  const de = switchListing(us, 'US', 'DE')
  for (const k of ['url', 'enName', 'price', 'offerPrice']) assert.equal(de[k], '')
  const back = switchListing({ ...de, enName: 'Geschenkbox', price: '40,12' }, 'DE', 'US')
  assert.equal(back.offerPrice, '$300.00')
  assert.equal(back.url, us.url)
  assert.doesNotMatch(context(back, 'US'), /Geschenkbox|40,12/)
  assert.equal(switchListing(back, 'US', 'DE').offerPrice, '40,12 €')
  const archive = { ...initial, products: [back], active: back.id }
  assert.equal(validateProject(archive).products.length, 1)
  back.local.DE.url = 'data:bad'
  assert.throws(() => validateProject(archive))
})
test('Connector-dependent work has a scoped preview and no mutation permission', () => {
  for (const [id, service] of Object.entries(services)) {
    const message = serviceRequest(id, '', '补充说明', 'JP')
    assert.match(message, /日本.*日语/)
    assert.match(message, /不执行外部操作/)
    assert.ok(message.includes(service.choices[0]))
  }
})
