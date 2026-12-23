import {
  channels,
  locations,
  marketDay,
  metricNames,
  planWeek,
  review,
  shiftDay,
  weekStart,
} from '../src/operations.js'

const windows = { previous: -7, current: 0, next: 7 }
export const tool = {
  name: 'operations_week',
  description:
    '只读查看当前账户已保存的当前商品和市场的七日运营计划、执行进度、手填指标和复盘建议。周期与「今日运营」一致。完成仅代表人工勾选，指标缺失时不得推算。不会改项目或发布内容。',
  inputSchema: {
    type: 'object',
    properties: {
      week: {
        type: 'string',
        enum: Object.keys(windows),
        description: '默认 current 为当前七天。previous 为上一个七天，next 为下一个七天。',
      },
    },
    additionalProperties: false,
  },
  annotations: { readOnlyHint: true, destructiveHint: false, openWorldHint: false },
}

function success(structuredContent, text) {
  return { resultType: 'complete', isError: false, structuredContent, content: [{ type: 'text', text }] }
}

// Only fixed labels, validated wall times and counts enter the task list.
// Never return stored links, copy, personal notes or the rest of the project.
function item(day) {
  const metrics = metricNames(day.channel).map((label, i) => ({
    label,
    value: /^\d{1,12}$/.test(day.metrics[i]) ? Number(day.metrics[i]) : null,
  }))
  const { summary, next, invalid } = review(day)
  return {
    date: day.date,
    time: day.at == null ? null : day.time,
    platform: channels[day.channel],
    task: day.title,
    checks: day.checks,
    done: day.done,
    metrics,
    summary: summary || null,
    needsReview: invalid || day.at == null,
    next: day.at == null ? '请在工作台修正当地计划时间。' : next,
  }
}

export function report(args, read, now = new Date()) {
  if (!args || typeof args !== 'object' || Array.isArray(args) || Object.keys(args).some((k) => k !== 'week'))
    return { code: 'INVALID' }
  const period = Object.hasOwn(args, 'week') ? args.week : 'current'
  if (typeof period !== 'string' || !Object.hasOwn(windows, period)) return { code: 'INVALID' }
  const snapshot = read()
  if (snapshot.code) return snapshot
  if (!snapshot.value)
    return success({ rev: 0, days: [] }, '当前账户还没有保存项目，请先在工作台添加商品并保存。')
  try {
    const { market, active, data, products } = snapshot.value.project
    const product = products.find((p) => p.id === active)
    const state = data['operations-' + active + '-' + market]
    const today = marketDay(market, now)
    const start = shiftDay(weekStart(state, today), windows[period])
    // Product fields and draft generation aren't needed for a numeric review.
    const days = planWeek({ id: active }, market, state, '', start, { drafts: false }).map(item)
    const done = days.filter((day) => day.done).length
    const measured = days.filter((day) => day.metrics.some((metric) => metric.value !== null)).length
    const zone = locations[market][0]
    const end = days.at(-1).date
    const summary = [
      `${market} · ${zone} · ${start} 至 ${end}`,
      `人工完成 ${done}/7，${measured} 天有手填数据。没有记录的指标为未知。`,
      ...days.map((day) => {
        const metrics = day.metrics.filter((m) => m.value !== null).map((m) => m.label + ' ' + m.value)
        return [
          day.date,
          day.time || '时间待核对',
          day.platform,
          day.task,
          day.done ? '已勾选完成' : '待办',
          ...metrics,
          day.summary,
          day.next,
        ]
          .filter(Boolean)
          .join(' · ')
      }),
    ].join('\n')
    return success(
      {
        rev: snapshot.rev,
        product: { id: active, name: product.name.slice(0, 80) },
        market,
        zone,
        start,
        end,
        done,
        measured,
        days,
      },
      summary,
    )
  } catch {
    return { code: 'CORRUPT' }
  }
}
