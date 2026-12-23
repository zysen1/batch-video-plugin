import test from 'node:test'
import assert from 'node:assert/strict'
import { adInputs, adForecast, adReviewTask, contextForAds } from '../src/adcoach.js'

test('A new SKU has no synthetic spending assumptions, even if a blank money field is explicit', () => {
  const empty = adInputs({}, 'US')
  assert.deepEqual(empty, { price: '', cost: '', profit: '', orders: '' })
  assert.equal(adForecast({ ...empty, price: '24.50' }, 'US').status, 'empty')
  assert.equal(contextForAds({ ...empty, cost: '0' }, 'US'), '')
  assert.equal(adInputs({ price: '' }, 'JP', true).price, '')
  assert.equal(adInputs({}, 'US', true).cost, '24')
  assert.equal(adInputs({}, 'JP', true).cost, '2400')
})

test('Cost, planned profit and paid orders produce distinct caps and thresholds in cents', () => {
  const data = { price: '48.00', cost: '24', profit: '8', orders: 10 }
  const f = adForecast(data, 'US')
  assert.equal(f.status, 'ready')
  assert.equal(f.cash(f.margin), '$24.00')
  assert.equal(f.cash(f.limit), '$16.00')
  assert.equal(f.cash(f.budget), '$160.00')
  assert.equal(f.breakeven, '2.00')
  assert.equal(f.target, '3.00')
  const text = contextForAds(data, 'US')
  assert.match(text, /保本 ROAS ≥ 2\.00/)
  assert.match(text, /目标 ROAS ≥ 3\.00/)
  assert.match(text, /若广告带来 10 单/)
  const cents = adForecast({ price: 0.3, cost: 0.2, profit: 0.1 }, 'GB')
  assert.equal(cents.status, 'zero')
  assert.equal(cents.cash(cents.limit), '£0.00')
  assert.equal(cents.target, null)
})

test('Ambitious profit goals, losses and missing costs do not imply available ad spend', () => {
  for (const [cost, profit, status] of [
    [12, 0, 'loss'],
    [9, 2, 'short'],
    [10, 0, 'zero'],
  ]) {
    const data = { price: 10, cost, profit, orders: 100 }
    const f = adForecast(data, 'US')
    assert.equal(f.status, status)
    assert.equal(f.target, null)
    assert.ok(f.budget === null || f.budget === 0)
    assert.doesNotMatch(contextForAds(data, 'US'), /Infinity|NaN|undefined|\-\$/)
  }
  assert.equal(adForecast({ price: 12, cost: 0 }, 'GB').target, '1.00')
  assert.equal(adForecast({ price: 12 }, 'GB').breakeven, undefined)
})

test('Decimal comma, whole yen and upward-rounded target ROAS remain consistent', () => {
  const euro = adForecast({ price: '１９，９９', cost: '7,99' }, 'DE')
  assert.equal(euro.currency, 'EUR')
  assert.equal(euro.cash(euro.limit), '€12.00')
  assert.equal(euro.breakeven, '1.67')
  assert.equal(euro.target, euro.breakeven)
  assert.equal(euro.budget, null)
  const yen = adForecast({ price: '４８００', cost: '１５００', profit: 300, orders: 7 }, 'JP')
  assert.equal(yen.currency, 'JPY')
  assert.equal(yen.cash(yen.limit), '¥3,000')
  assert.equal(yen.cash(yen.budget), '¥21,000')
  assert.equal(yen.breakeven, '1.46')
  assert.equal(yen.target, '1.60')
})

test('Invalid numbers, grouping separators, fractions of a yen and negative inputs cannot be sent', () => {
  const base = { price: '10', cost: 4 }
  for (const [key, invalid, market = 'US'] of [
    ['price', '0'],
    ['price', '1e3'],
    ['price', '1,000'],
    ['cost', '1.2', 'JP'],
    ['cost', '0.009'],
    ['cost', 'NaN'],
    ['profit', '-2'],
    ['orders', '-1'],
    ['orders', 0],
    ['orders', '2.5'],
    ['orders', '100000'],
  ]) {
    const input = { ...base, [key]: invalid }
    const result = adForecast(input, market)
    assert.equal(result.status, 'invalid')
    assert.ok(result.errors[key])
    assert.equal(contextForAds(input, market), '')
  }
})

test('Screenshot analysis does not leak the file or use demo assumptions as business data', () => {
  const state = { price: '48', cost: '24', image: 'data:image/jpeg;base64,nope', email: 'person@example.org' }
  const task = adReviewTask(state, 'US')
  assert.match(task, /每单实收 \$48\.00/)
  assert.match(task, /若未收到图片/)
  assert.doesNotMatch(task, /base64|person@example/)
  const sample = adReviewTask({ ...state, sample: true }, 'US')
  assert.doesNotMatch(sample, /\$48/)
  assert.match(sample, /不要假设/)
  assert.deepEqual(Object.keys(adInputs(state, 'US')), ['price', 'cost', 'profit', 'orders'])
})
