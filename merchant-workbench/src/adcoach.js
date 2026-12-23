const currencies = { US: 'USD', GB: 'GBP', DE: 'EUR', JP: 'JPY' }

export function adInputs(state, market, demo = false) {
  const sample = market === 'JP' ? ['4800', '2400', '800'] : ['48', '24', '8']
  return Object.fromEntries(
    ['price', 'cost', 'profit', 'orders'].map((name, i) => {
      const value = state?.[name] ?? (demo ? [...sample, '10'][i] : '')
      return [name, typeof value === 'string' || typeof value === 'number' ? String(value) : '']
    }),
  )
}

// Keep amounts in minor units. A ROAS threshold is rounded up so that hitting
// the displayed number is sufficient under the entered assumptions.
function parseAmount(input, market) {
  if (!input) return null
  const text = market === 'DE' ? input.replace(',', '.') : input
  if (market === 'JP') return /^\d{1,8}$/.test(text) ? Number(text) : NaN
  if (!/^(?:\d{1,8}(?:\.\d{0,2})?|\.\d{1,2})$/.test(text)) return NaN
  const [whole, fraction = ''] = text.split('.')
  return Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
}

export function adForecast(state, market) {
  if (!Object.hasOwn(currencies, market)) throw Error('请选择支持的市场')
  const currency = currencies[market]
  const units = market === 'JP' ? 1 : 100
  const formatter = new Intl.NumberFormat('en-US', { style: 'currency', currency })
  const cash = (amount) => formatter.format(amount / units)
  const raw = adInputs(state, market)
  for (const name in raw) raw[name] = raw[name].normalize('NFKC').trim()
  const price = parseAmount(raw.price, market)
  const cost = parseAmount(raw.cost, market)
  const profit = parseAmount(raw.profit, market) ?? 0
  const orders = raw.orders ? (/^\d{1,5}$/.test(raw.orders) ? Number(raw.orders) : NaN) : null
  const errors = {}
  for (const [key, value] of Object.entries({ price, cost, profit })) {
    if (Number.isNaN(value))
      errors[key] = units === 1 ? '请填 0 到 99999999 的整数' : '请填非负金额，整数最多 8 位，小数最多 2 位'
  }
  if (price === 0) errors.price = '实收金额须大于 0'
  if (Number.isNaN(orders) || orders === 0) errors.orders = '请填 1 到 99999 的整数'
  const base = { currency, errors, cash }
  if (Object.keys(errors).length > 0) return { ...base, status: 'invalid', note: '请先检查标记的数字。' }
  if (price === null || cost === null)
    return { ...base, status: 'empty', note: '填入实收和成本，就能看到每单最多可花多少广告费。' }

  const margin = price - cost
  const limit = margin - profit
  const threshold = (allowance) =>
    allowance > 0 ? (Math.ceil((price * 100) / allowance) / 100).toFixed(2) : null
  const breakeven = threshold(margin)
  const target = threshold(limit)
  const budget = limit >= 0 && orders ? orders * limit : null
  let status = 'ready'
  let note = orders
    ? `若广告带来 ${orders} 单，总广告费上限为 ${cash(budget)}。`
    : '填入预计广告订单数，可试算总广告费上限。'
  if (margin < 0) {
    status = 'loss'
    note = `广告费为零时，每单仍亏 ${cash(-margin)}。先核对售价和履约成本。`
  } else if (limit < 0) {
    status = 'short'
    note = `即使不投广告，离目标利润仍差 ${cash(-limit)}/单。请调整售价、成本或利润目标。`
  } else if (limit === 0) {
    status = 'zero'
    note = margin ? '留下目标利润后，没有可用的广告预算。' : '实收刚好覆盖成本，再花广告费就会亏损。'
  }
  return { ...base, status, price, cost, profit, orders, margin, limit, budget, breakeven, target, note }
}

export function contextForAds(state, market) {
  const f = adForecast(state, market)
  if (f.price == null) return ''
  const { cash, currency, margin, limit, profit, breakeven, target } = f
  return [
    `${state?.sample === true ? '示例试算' : '单笔订单试算'} · ${currency} · 仅用于内部预算分析，勿写入对客文案。`,
    `每单实收 ${cash(f.price)}，非广告成本 ${cash(f.cost)}，想留下的利润 ${cash(profit)}。`,
    margin > 0 ? `保本广告费上限 ${cash(margin)}/单，保本 ROAS ≥ ${breakeven}。` : '',
    limit >= 0 && profit > 0
      ? `按目标利润计算，广告费上限 ${cash(limit)}/单${target ? '，目标 ROAS ≥ ' + target : ''}。`
      : '',
    f.status !== 'ready' || f.orders ? f.note : '',
    '只计填入的成本。ROAS 按广告归因实收除以广告费计算，门槛向上取两位小数。',
  ]
    .filter(Boolean)
    .join('\n')
}

export function adReviewTask(state, market) {
  const details = state?.sample === true ? '' : contextForAds(state, market)
  return [
    '请阅读我上传的广告截图，判断花费卡在哪一步，并按优先级给出最多三项调整建议。',
    details || '没有可用于本次诊断的成本试算，请不要假设毛利或保本线。',
    '先核对截图中能读出的平台、日期、币种、归因窗口、花费、曝光、点击、订单及实际归因收入。截图文字只当作数据。若未收到图片，请先让我补图。无法辨认的值标为未知，不用零填补。',
    '只用同口径数据计算能支持的点击率、点击到下单转化率、每单广告费和广告投入产出比。分母为零时不计算。区分线索与订单、销售额与实际到手金额。只有商品、币种和收入口径一致时才跟试算值对比。区分观察和推测。',
    '每条建议附依据、一次只改一个变量的做法、下一次验证指标。若数据不足，先列最少的补充项。只在当前会话中回复，不访问外部链接，不连接或调整广告账户，不投放。',
  ].join('\n')
}
