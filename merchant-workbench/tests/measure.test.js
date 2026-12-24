import test from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from 'vite'
import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'

const server = await createServer({
  configFile:false, appType:'custom', server:{middlewareMode:true, watch:null, hmr:false, ws:false},
  optimizeDeps:{noDiscovery:true}
})
const {default:Measure, aggregate, buildTrackingUrl, normalizeRecord, parseMetrics, metricsCSV, mergeRecords,
  trackingPair, variantTags} = await server.ssrLoadModule('/src/Measure.jsx')
await server.close()

const base = {sku:'VE-01', market:'US', currency:'USD'}
const first = {
  ...base, campaign:'Winter', source:'tiktok', medium:'paid_social', content:'demo_A', origin:'Orders, "USA"',
  start:'2026-03-01', end:'2026-03-15', impressions:10000, clicks:100, sessions:80, orders:5,
  refunds:2, revenue:249.90, spend:100
}

const tracking = {
  source:'facebook', medium:'organic_social', campaign:'ve-01_us', content:'dive_a', contentB:'dive_b',
  url:'https://shop.example/p/bottle?variant=12#glacier'
}
const render = (state, context) => renderToStaticMarkup(React.createElement(Measure, {
  product:{sku:base.sku, id:'vela', name:'Demo', url:'https://shop.example/other'},
  market:base.market, state, tracking:context
}))

test('Creative handoff preserves both tags and the original product page without borrowing a manual link', () => {
  const pair = trackingPair({...tracking, extra:'ignore'})
  assert.deepEqual(pair,tracking)
  for (const version of ['A','B']) {
    const tags = variantTags(pair, version)
    const link = new URL(buildTrackingUrl(pair.url, tags))
    assert.equal(link.hash,'#glacier')
    assert.equal(link.searchParams.get('variant'),'12')
    assert.deepEqual(Object.fromEntries([...link.searchParams].filter(([k])=>k.startsWith('utm_'))), {
      utm_source:'facebook', utm_medium:'organic_social', utm_campaign:'ve-01_us',
      utm_content:version==='A' ? 'dive_a' : 'dive_b'
    })
  }
  assert.equal(trackingPair({...tracking,url:'javascript:alert(1)'}).url,'')
  assert.equal(trackingPair({...tracking,contentB:'dive_a'}),null)
  assert.equal(trackingPair({...tracking,contentB:'=fn()'}),null)
  const campaign = 'v'.repeat(100) + '_us'
  assert.equal(trackingPair({...tracking,campaign}).campaign,campaign)
  assert.equal(normalizeRecord({...first,campaign},base).campaign,campaign)
  const html = render({link:{campaign:'old_manual'}},pair)
  assert.match(html,/录入 A 版/)
  assert.match(html,/录入 B 版/)
  assert.match(html,/ve-01_us/)
  assert.doesNotMatch(html,/old_manual|有点击，为什么没订单/)
})

test('Pair reports use same-period rows from one source, medium and campaign only', () => {
  const a = {...first,...variantTags(tracking,'A'),orders:2}
  const b = {...first,...variantTags(tracking,'B'),orders:7}
  const rows = [
    a, {...b,source:'reddit'}, {...b,medium:'paid_social'}, {...b,campaign:'unrelated'},
    {...b,content:'third_asset'}, {...b,start:'2026-02-01',end:'2026-02-15'}
  ]
  const partial = render({rows},tracking)
  assert.match(partial,/编辑 A 版/)
  assert.match(partial,/录入 B 版/)
  assert.match(partial,/本期原始记录 · 1/)
  const {next,duplicates} = mergeRecords(rows,[b])
  assert.equal(duplicates,0)
  assert.equal(next.length,rows.length+1)
  const complete = render({rows:next},tracking)
  assert.match(complete,/编辑 B 版/)
  assert.match(complete,/本期原始记录 · 2/)
  assert.match(complete,/dive_b 录得 7 笔订单/)
  assert.doesNotMatch(complete,/third_asset|unrelated|Reddit/)
  assert.deepEqual(parseMetrics(metricsCSV([a,b]),base),[a,b])
})

test('Shorts profile links keep organic channel attribution separate from previous tracking and paid reports', () => {
  const state = {
    link:{source:'facebook', campaign:'old_manual', content:'old_test'},
    tracking,
    shortsProfileLink:{landing:'https://shop.example/products/bottle?variant=91'}
  }
  const home = render(state,{entry:'youtube'})
  assert.match(home,/YouTube Shorts/)
  assert.match(home,/utm_source=youtube&amp;utm_medium=organic_social/)
  assert.match(home,/utm_content=channel_profile/)
  assert.match(home,/variant=91/)
  assert.match(home,/频道资料/)
  assert.doesNotMatch(home,/old_manual|old_test|录入 A 版/)
  const rows = [normalizeRecord({...first, source:'youtube', medium:'organic_social',
    impressions:'',clicks:'',spend:'',content:'channel_profile'},base)]
  assert.equal(aggregate(rows).ctr,null)
  assert.equal(aggregate(rows).roas,null)
  assert.deepEqual(parseMetrics(metricsCSV(rows),base),rows)
})

test('Manual entry stays available without a handoff, including a previously saved pair', () => {
  const html = render({tracking,rows:[first]})
  assert.match(html,/继续 A\/B 对比/)
  assert.match(html,/按渠道/)
  assert.match(html,/Winter/)
  assert.match(html,/录入数据/)
  assert.doesNotMatch(html,/录入 B 版/)
  assert.match(render({}),/有点击，为什么没订单/)
  assert.match(render({}, {source:'tiktok'}),/有点击，为什么没订单/)
})

test('UTM links retain variant and hash while replacing stale campaign tags', () => {
  const result = new URL(buildTrackingUrl('https://shop.example/products/b?variant=251&UTM_ID=old&utm_content=old#blue',
    {...first,content:'蹦极 #2 &x=y'}))
  assert.equal(result.hash, '#blue')
  assert.equal(result.searchParams.get('variant'),'251')
  assert.equal(result.searchParams.has('UTM_ID'), false)
  assert.equal(result.searchParams.get('utm_source'), 'tiktok')
  assert.deepEqual(result.searchParams.getAll('utm_content'), ['蹦极 #2 &x=y'])
  assert.equal(result.searchParams.has('x'),false)
  for (const input of ['https://www.amazon.co.jp/dp/example','javascript:alert(1)','http://shop.example','https://user:pass@shop.example'])
    assert.throws(()=>buildTrackingUrl(input,first))
})

test('Weighted rates exclude organic sales from paid ROAS and preserve missing values', () => {
  const organic = {...first,medium:'organic_social',spend:null,revenue:500.1,orders:20,impressions:1000,clicks:50,sessions:50}
  const total = aggregate([first,organic])
  assert.equal(total.roas, 2.499)
  assert.equal(total.costPerOrder,20)
  assert.equal(total.revenue,750)
  assert.equal(total.orders,25)
  assert.equal(total.ctr,150/11000)
  assert.equal(total.conversion,25/130)
  const incomplete = aggregate([first,{...first,revenue:null,orders:null}])
  assert.equal(incomplete.roas,null)
  assert.equal(incomplete.orders,null)
  assert.equal(incomplete.conversion,null)
  assert.equal(aggregate([{...first,orders:0}]).conversion,0)
  assert.equal(aggregate([{...first,sessions:0}]).conversion,null)
  assert.equal(aggregate([organic]).roas,null)
  assert.equal(aggregate([organic]).costPerOrder,null)
})

test('Import preview and commit count the same collisions across periods and versions', () => {
  const stored = [first, {...first,content:'demo_B'}, {...first,start:'2026-02-01'}]
  const replacement = {...first,revenue:800}
  const plan = mergeRecords(stored,[replacement,{...first,source:'facebook'}])
  assert.equal(plan.duplicates,1)
  assert.equal(plan.next.length,4)
  assert.equal(plan.next[0].revenue,800)
  assert.deepEqual(plan.next.slice(2),stored.slice(1))
  assert.equal(stored[0].revenue,249.9)
})

test('CSV round-trip preserves commas, quotes, negative net revenue, nulls and observed zeros', () => {
  const rows = [first,{...first, source:'facebook', revenue:-8.75, spend:null, refunds:0}]
  assert.deepEqual(parseMetrics(metricsCSV(rows),base),rows)
  assert.equal(normalizeRecord({...first,clicks:'1,567'},base).clicks,1567)
  assert.equal(normalizeRecord({...first,sessions:' '},base).sessions,null)
  assert.throws(()=>parseMetrics(metricsCSV([first,first]),base),/只能有一条/)
  assert.throws(()=>parseMetrics(metricsCSV([{...first,currency:'EUR'}]),base),/币种/)
  assert.throws(()=>parseMetrics(metricsCSV([{...first,sku:'Other'}]),base),/SKU/)
  assert.throws(()=>parseMetrics(metricsCSV([{...first,start:'2026-02-31'}]),base),/日期/)
  assert.throws(()=>parseMetrics(metricsCSV([{...first,orders:1.75}]),base),/非负整数/)
  assert.throws(()=>parseMetrics('sku,market\n"broken',base),/引号/)
  assert.throws(()=>normalizeRecord({...first,content:'=unsafe()'},base),/素材版本/)
})
