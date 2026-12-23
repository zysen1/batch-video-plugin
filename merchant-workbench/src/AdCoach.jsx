import React, { useRef, useState } from 'react'
import { ArrowRight, Bookmark, Copy, ImagePlus, ScanLine, Sparkles, X } from 'lucide-react'
import { markets, readImage } from './domain.js'
import { adForecast, adInputs, adReviewTask, contextForAds } from './adcoach.js'
import './adcoach.css'

const fields = [
  ['price', '每单实收', '折后金额'],
  ['cost', '每单非广告成本', '货款、运费等'],
  ['profit', '目标每单利润', '留空按保本算'],
  ['orders', '预计广告订单数', '选填'],
]

function AdScreenshot({ ask, go, values, market, toast }) {
  const input = useRef()
  const [image, setImage] = useState('')
  const [busy, setBusy] = useState(false)
  async function pick(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setBusy(true)
    setImage('')
    try {
      setImage(await readImage(file))
    } catch (error) {
      toast(error.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="ad-review">
      <div className="ad-review-head">
        <div className="ad-review-title">
          <ScanLine />
          <div>
            <h3>已经在投广告？用截图复盘</h3>
            <p>先遮住账号、客户和订单信息。截图不存入项目，确认后才发给豆包。</p>
          </div>
        </div>
        <div className="ad-ops">
          <input
            ref={input}
            hidden
            type="file"
            aria-label="广告后台截图"
            accept="image/png,image/jpeg,image/webp"
            onChange={pick}
          />
          <button className="btn" disabled={busy} onClick={() => input.current.click()}>
            <ImagePlus />
            {busy ? '读取中…' : image ? '换一张' : '选择广告截图'}
          </button>
          {!image && (
            <button className="textBtn" onClick={() => go('measure')}>
              手动录入数据 <ArrowRight />
            </button>
          )}
        </div>
      </div>
      {image && (
        <>
          <div className="ad-shot">
            <img src={image} alt="待确认的广告截图" />
            <button className="ico" aria-label="移除广告截图" onClick={() => setImage('')}>
              <X />
            </button>
          </div>
          <div className="ad-review-head">
            <small>核对文字是否清晰。豆包会检查广告花费、点击和订单，给出调整建议。</small>
            <button
              className="btn primary"
              onClick={() => ask('看截图复盘广告', adReviewTask(values, market), image)}
            >
              <Sparkles />
              让豆包复盘
            </button>
          </div>
        </>
      )}
    </section>
  )
}

export default function AdCoach({ product, market, state, update, ask, go, addDraft, toast, copy }) {
  const sample = product.id === 'vela'
  const values = { ...adInputs(state, market, sample), sample }
  const result = adForecast(values, market)
  const { cash, price, cost, profit, limit, breakeven, target, errors } = result
  const valid = price != null
  const impossible = valid && limit < 0
  const report = contextForAds(values, market)
  const title = `${sample ? '示例 · ' : ''}${product.name} · ${markets[market]}广告预算`
  const exportText = title + '\n' + report
  const change = (key, value) =>
    update((prev) => ({ ...adInputs(prev, market, sample), sample, [key]: value }))
  return (
    <div className="ad-coach">
      <div className="ad-plan">
        <section className="ad-entry">
          <div className="ad-row">
            <h3>一单能花多少广告费？</h3>
            <small>
              {sample && <em>示例试算 · </em>}
              {result.currency}
            </small>
          </div>
          <div className="ad-fields">
            {fields.map(([key, label, hint]) => (
              <label key={key}>
                {label}
                <input
                  aria-label={label}
                  type="text"
                  inputMode={key === 'orders' || market === 'JP' ? 'numeric' : 'decimal'}
                  value={values[key]}
                  placeholder={hint}
                  maxLength={16}
                  onChange={(e) => change(key, e.target.value)}
                  aria-invalid={!!errors[key]}
                  aria-describedby={errors[key] ? 'ad-error-' + key : undefined}
                />
                {errors[key] && <small id={'ad-error-' + key}>{errors[key]}</small>}
              </label>
            ))}
          </div>
          <p>成本填货款、运费、平台费等每单支出的总和。计算只含已填成本，所有金额用同一币种。</p>
        </section>
        <section className="ad-result">
          <div aria-live="polite" aria-atomic="true">
            <div className="ad-row ad-totals">
              <div>
                每单广告上限
                <b className={impossible ? 'ad-alert' : ''}>
                  {!valid ? '—' : impossible ? '目标不可达' : cash(limit)}
                </b>
              </div>
              <div>
                保本回报（ROAS）<b>{breakeven ? breakeven + '×' : '—'}</b>
              </div>
            </div>
            {valid && !impossible && (
              <>
                <div className="ad-strip" aria-hidden="true">
                  {[cost, limit, profit].map((value, i) => (
                    <i key={i} style={{ width: (100 * value) / price + '%' }} />
                  ))}
                </div>
                <div className="ad-legend">
                  <span>成本 {cash(cost)}</span>
                  <span>广告 {cash(limit)}</span>
                  <span>利润 {cash(profit)}</span>
                </div>
              </>
            )}
            <p className="ad-note">{result.note}</p>
            {valid && target && (
              <p>
                每花 {cash(100)} 广告费，收回 {cash(Math.round(Number(breakeven) * 100))} 可保本
                {profit > 0 &&
                  target !== breakeven &&
                  `，收回 ${cash(Math.round(Number(target) * 100))} 可留足目标利润`}
                。
              </p>
            )}
          </div>
          <div className="ad-ops">
            <button className="btn" disabled={!report} onClick={() => copy(exportText)}>
              <Copy />
              复制结果
            </button>
            <button
              className="btn primary"
              disabled={!report}
              onClick={() => addDraft(title, exportText, '广告预算')}
            >
              <Bookmark />
              存草稿
            </button>
          </div>
        </section>
      </div>
      <AdScreenshot
        key={product.id + market}
        ask={ask}
        go={go}
        values={values}
        market={market}
        toast={toast}
      />
    </div>
  )
}
